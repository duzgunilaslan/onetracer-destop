# PFX Certificate Oluşturma ve EXE İmzalama Rehberi

> **Proje:** Onedocs
> **Tarih:** 23.02.2026
> **Platform:** Windows 11

---

## 1. Self-Signed Code Signing Sertifikası Oluşturma

PowerShell'i **Administrator** olarak aç ve aşağıdaki komutu çalıştır:

```powershell
New-SelfSignedCertificate -Type Custom `
  -Subject "CN=Onedocs, O=Onedocs, C=TR" `
  -KeyUsage DigitalSignature `
  -FriendlyName "Onedocs Code Signing Certificate" `
  -CertStoreLocation "Cert:\CurrentUser\My" `
  -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
```

### Parametre Açıklamaları

| Parametre | Değer | Açıklama |
|---|---|---|
| `-Type` | `Custom` | Özel amaçlı sertifika tipi |
| `-Subject` | `"CN=Onedocs, O=Onedocs, C=TR"` | **CN** = Common Name (sahip adı), **O** = Organization, **C** = Country |
| `-KeyUsage` | `DigitalSignature` | Sertifikanın dijital imza için kullanılacağını belirtir |
| `-FriendlyName` | `"Onedocs Code Signing Certificate"` | Sertifika yöneticisinde görünen kolay okunur ad |
| `-CertStoreLocation` | `"Cert:\CurrentUser\My"` | Sertifikanın kaydedileceği Windows depo yolu |
| `-TextExtension` | `2.5.29.37={text}1.3.6.1.5.5.7.3.3` | **Code Signing** Extended Key Usage (EKU) OID değeri |

### Çıktı

Komut çalıştıktan sonra bir **Thumbprint** değeri döner. Bu değer sertifikanın benzersiz parmak izidir ve sonraki adımlarda kullanılır.

```
Thumbprint                                Subject
----------                                -------
D9A00C032470D777ACC0A28223FD54E62C99F999  CN=Onedocs, O=Onedocs, C=TR
```

> **Thumbprint değerini not et!** Sonraki adımlarda `<THUMBPRINT>` yazan yerlere bu değeri yazacaksın.

---

## 2. Sertifikayı PFX Dosyası Olarak Dışa Aktarma

PFX (Personal Information Exchange) formatı, sertifika + private key'i tek bir dosyada şifreli olarak saklar.

```powershell
$password = ConvertTo-SecureString -String "Onedocs2025!" -Force -AsPlainText

Export-PfxCertificate `
  -Cert "Cert:\CurrentUser\My\<THUMBPRINT>" `
  -FilePath "C:\Users\samet\Desktop\Onedocs.pfx" `
  -Password $password
```

### Parametre Açıklamaları

| Parametre | Değer | Açıklama |
|---|---|---|
| `-Cert` | `"Cert:\CurrentUser\My\<THUMBPRINT>"` | Dışa aktarılacak sertifikanın depo yolu + Thumbprint |
| `-FilePath` | `"C:\Users\samet\Desktop\Onedocs.pfx"` | PFX dosyasının kaydedileceği konum |
| `-Password` | `$password` | PFX dosyasını koruyacak şifre |

### Çıktı

```
Mode                 LastWriteTime         Length Name
----                 -------------         ------ ----
-a----        23.02.2026     12:33           2734 Onedocs.pfx
```

> **PFX dosyası ve şifresini güvenli bir yerde sakla.** Bu dosyaya sahip olan herkes sertifikanla imza atabilir.

---

## 3. Sertifikayı Güvenilen Kök Deposuna Ekleme

Self-signed sertifikalar varsayılan olarak Windows tarafından güvenilmez. İmza doğrulamasının "Valid" dönmesi için sertifikayı **Trusted Root Certification Authorities** deposuna eklememiz gerekir:

```powershell
$cert = Get-ChildItem Cert:\CurrentUser\My\<THUMBPRINT>
$store = New-Object System.Security.Cryptography.X509Certificates.X509Store("Root", "CurrentUser")
$store.Open("ReadWrite")
$store.Add($cert)
$store.Close()
```

### Adım Adım Ne Yapıyor

1. **Get-ChildItem** — Sertifikayı My deposundan alır
2. **New-Object X509Store** — Güvenilen kök sertifika deposunu açar (`Root` = Trusted Root, `CurrentUser` = mevcut kullanıcı)
3. **Open("ReadWrite")** — Depoya yazma yetkisiyle erişir
4. **Add($cert)** — Sertifikayı depoya ekler
5. **Close()** — Depo bağlantısını kapatır

> **Not:** Bu işlem sadece **kendi bilgisayarında** geçerlidir. Diğer kullanıcıların bilgisayarlarında bu sertifika güvenilmez olarak görünecektir.

---

## 4. EXE Dosyasını İmzalama

Sertifika ile EXE dosyasına Authenticode imzası atılır:

```powershell
Set-AuthenticodeSignature `
  -FilePath "C:\Users\samet\Downloads\onedocs-v1.0.40-windows-x86_64-setup.exe" `
  -Certificate (Get-ChildItem Cert:\CurrentUser\My\<THUMBPRINT>) `
  -TimestampServer "http://timestamp.comodoca.com/authenticode" `
  -HashAlgorithm SHA256
```

### Parametre Açıklamaları

| Parametre | Değer | Açıklama |
|---|---|---|
| `-FilePath` | EXE dosya yolu | İmzalanacak dosya |
| `-Certificate` | Thumbprint ile sertifika | İmzalama için kullanılacak sertifika |
| `-TimestampServer` | `http://timestamp.comodoca.com/authenticode` | Zaman damgası sunucusu (imzanın ne zaman atıldığını kanıtlar) |
| `-HashAlgorithm` | `SHA256` | Hash algoritması (SHA256 güncel standarttır) |

### Timestamp Server Neden Gerekli?

Timestamp olmadan sertifikanın süresi dolduğunda imza geçersiz olur. Timestamp ile sertifika süresi dolsa bile, imza atıldığı anda sertifika geçerli olduğu kanıtlanır ve imza geçerli kalır.

### Alternatif Timestamp Sunucuları

| Sunucu | URL |
|---|---|
| Comodo/Sectigo | `http://timestamp.comodoca.com/authenticode` |
| DigiCert | `http://timestamp.digicert.com` |
| GlobalSign | `http://timestamp.globalsign.com/scripts/timstamp.dll` |
| Starfield | `http://tsa.starfieldtech.com` |

---

## 5. İmza Doğrulama

İmzanın başarılı olduğunu doğrulamak için:

```powershell
Get-AuthenticodeSignature -FilePath "C:\Users\samet\Downloads\onedocs-v1.0.40-windows-x86_64-setup.exe" | Format-List *
```

### Beklenen Çıktı

```
SignerCertificate      : CN=Onedocs, O=Onedocs, C=TR
                         Thumbprint: D9A00C032470D777ACC0A28223FD54E62C99F999

TimeStamperCertificate : CN=Sectigo Public Time Stamping Signer R36

Status                 : Valid
StatusMessage          : Signature verified.
SignatureType          : Authenticode
```

> **Status: Valid** ve **Signature verified** görüyorsan her şey doğru demektir.

---

## Özet

| Adım | Komut | Sonuç |
|---|---|---|
| Sertifika oluştur | `New-SelfSignedCertificate` | Thumbprint alınır |
| PFX dışa aktar | `Export-PfxCertificate` | `Onedocs.pfx` dosyası oluşur |
| Güvenilen depoya ekle | `X509Store.Add()` | Lokal makinede sertifika güvenilir olur |
| EXE imzala | `Set-AuthenticodeSignature` | Dosya Authenticode ile imzalanır |
| Doğrula | `Get-AuthenticodeSignature` | Status: Valid |

---

## Oluşturulan Dosyalar

| Dosya | Konum |
|---|---|
| PFX Sertifika | `C:\Users\samet\Desktop\Onedocs.pfx` |
| İmzalanan EXE | `C:\Users\samet\Downloads\onedocs-v1.0.40-windows-x86_64-setup.exe` |

## Sertifika Bilgileri

| Bilgi | Değer |
|---|---|
| Subject | `CN=Onedocs, O=Onedocs, C=TR` |
| Thumbprint | `D9A00C032470D777ACC0A28223FD54E62C99F999` |
| Geçerlilik | 23.02.2026 - 23.02.2027 |
| PFX Şifresi | `Onedocs2025!` |
| Timestamp | Sectigo (2036'ya kadar geçerli) |

---

## Önemli Notlar

- Bu **self-signed** (kendinden imzalı) bir sertifikadır, yalnızca **geliştirme ve test** amaçlıdır.
- Diğer kullanıcıların bilgisayarlarında **"bilinmeyen yayıncı"** uyarısı görünecektir.
- Üretim ortamı için **DigiCert**, **Sectigo**, **GlobalSign** gibi güvenilir bir CA'dan (Certificate Authority) sertifika satın alınmalıdır.
- PFX dosyasını ve şifresini **güvenli bir yerde** sakla, başkalarıyla paylaşma.
