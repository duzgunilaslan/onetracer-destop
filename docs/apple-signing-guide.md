# macOS App Signing & Notarization Rehberi

Bu rehber, ActivityWatch gibi bir macOS uygulamasını imzalayıp notarize etme sürecini adım adım anlatır. Amacı: kullanıcılar DMG'yi açtığında "kötü amaçlı yazılım" uyarısı çıkmaması.

## Genel Bakış

macOS'ta dağıtılan uygulamaların 3 aşamadan geçmesi gerekir:

```
1. Code Signing    → Uygulamayı geliştirici sertifikasıyla imzala
2. Notarization    → Apple'a gönder, otomatik güvenlik taramasından geçir
3. Stapling        → Notarization biletini DMG'ye yapıştır (offline doğrulama)
```

Bu 3 adım tamamlanmazsa macOS Gatekeeper şu uyarıyı gösterir:
> "X, içinde kötü amaçlı bir yazılım olup olmadığı Apple tarafından denetlenemediği için açılamıyor."

## Ön Gereksinimler

### 1. Apple Developer Hesabı
- [developer.apple.com](https://developer.apple.com) — yıllık $99
- Hesap türü: Individual veya Organization

### 2. "Developer ID Application" Sertifikası
- Bu sertifika Mac App Store **dışında** dağıtılan uygulamalar için gereklidir
- Mac App Store'da dağıtıyorsan "Apple Distribution" sertifikası kullanılır
- Her sertifika bir **private key** ile eşleşir — key olmadan sertifika işe yaramaz

### 3. App-Specific Password
- Notarization API'ye erişim için gerekli
- [appleid.apple.com](https://appleid.apple.com) → Sign-In & Security → App-Specific Passwords

### 4. Xcode Command Line Tools
```bash
xcode-select --install
```

---

## Adım 1: Sertifika Oluşturma

### 1.1 Private Key ve CSR (Certificate Signing Request) Oluştur

CSR, Apple'a "benim için sertifika oluştur" demek için kullanılır. CSR oluşturulurken bir private key de oluşur — **bu key'i kaybetme**.

```bash
# Private key + CSR oluştur
openssl req -new -newkey rsa:2048 -nodes \
  -keyout codesign_key.key \
  -out codesign.csr \
  -subj "/emailAddress=SENIN_EMAILIN/CN=SENIN_ADIN/C=TR"
```

Bu komut 2 dosya oluşturur:
- `codesign_key.key` — Private key (GİZLİ, kimseyle paylaşma)
- `codesign.csr` — Certificate Signing Request (Apple'a yüklenecek)

### 1.2 Apple Developer Portal'da Sertifika Al

1. [developer.apple.com/account/resources/certificates/add](https://developer.apple.com/account/resources/certificates/add) adresine git
2. **"Developer ID Application"** seç → Continue
3. **"G2 Sub-CA"** seçili kalsın → Continue
4. **"Choose File"** → `codesign.csr` dosyasını yükle
5. **Download** → `.cer` dosyasını indir

### 1.3 Sertifika ve Key'i Keychain'e Yükle

```bash
# Sertifikayı yükle
security import developerID_application.cer -k ~/Library/Keychains/login.keychain-db

# Private key'i yükle
security import codesign_key.key -k ~/Library/Keychains/login.keychain-db
```

### 1.4 Doğrulama

```bash
security find-identity -v -p codesigning
```

Çıktıda şunu görmelisin:
```
1) XXXX "Developer ID Application: Senin Adın (TEAMID)"
   1 valid identities found
```

Eğer `0 valid identities found` diyorsa:
- Sertifika ve private key eşleşmiyor demektir
- CSR'ı **bu Mac'te** oluşturup sertifikayı yeniden alman gerekir

---

## Adım 2: Code Signing (Uygulama İmzalama)

### 2.1 PyInstaller ile Build

ActivityWatch'ta `APPLE_PERSONALID` ortam değişkeni set edilirse PyInstaller otomatik imzalar:

```bash
export APPLE_PERSONALID="Developer ID Application: Duzgun ilaslan (9676F6G9LC)"
make dist/ActivityWatch.app
```

### 2.2 Manuel İmzalama (Gerekirse)

Eğer mevcut bir .app'i imzalamak istiyorsan:

```bash
# Tüm iç binary'leri recursive imzala
codesign --deep --force --options runtime \
  --sign "Developer ID Application: Duzgun ilaslan (9676F6G9LC)" \
  dist/ActivityWatch.app
```

### 2.3 İmza Doğrulama

```bash
# İmza detaylarını gör
codesign -dv --verbose=2 dist/ActivityWatch.app

# İmza geçerliliğini kontrol et
codesign --verify --deep --strict dist/ActivityWatch.app
```

Beklenen çıktı:
```
Authority=Developer ID Application: Duzgun ilaslan (9676F6G9LC)
Authority=Developer ID Certification Authority
Authority=Apple Root CA
```

---

## Adım 3: DMG Oluşturma ve İmzalama

### 3.1 DMG Oluştur

```bash
make dist/ActivityWatch.dmg
```

Veya manuel:
```bash
pip install dmgbuild
dmgbuild -s scripts/package/dmgbuild-settings.py \
  -D app=dist/ActivityWatch.app \
  "ActivityWatch" dist/ActivityWatch.dmg
```

### 3.2 DMG'yi İmzala

```bash
codesign --sign "Developer ID Application: Duzgun ilaslan (9676F6G9LC)" \
  dist/ActivityWatch.dmg
```

---

## Adım 4: Notarization (Apple Güvenlik Taraması)

Notarization, Apple'ın uygulamayı otomatik malware taramasından geçirmesidir. Geçerse bir "ticket" oluşturulur.

### 4.1 App-Specific Password Oluştur (Tek Seferlik)

1. [appleid.apple.com](https://appleid.apple.com) → Sign-In & Security
2. **App-Specific Passwords** → "+" ile yeni oluştur
3. İsim ver (ör: "activitywatch-notarize")
4. Oluşan `xxxx-xxxx-xxxx-xxxx` formatındaki parolayı kaydet

### 4.2 Notarization'a Gönder

```bash
xcrun notarytool submit dist/ActivityWatch.dmg \
  --apple-id "APPLE_ID_EMAILIN" \
  --team-id "TEAM_ID" \
  --password "xxxx-xxxx-xxxx-xxxx" \
  --wait
```

Parametreler:
- `--apple-id`: Apple Developer hesabının email'i
- `--team-id`: Developer portal'daki Team ID (Membership sayfasında)
- `--password`: App-specific password (Apple ID şifren DEĞİL)
- `--wait`: İşlem bitene kadar bekle (genellikle 2-5 dakika)

Beklenen çıktı:
```
Processing complete
  id: xxxxx-xxxx-xxxx-xxxx
  status: Accepted
```

### 4.3 Hata Durumunda Log Kontrol

Eğer `status: Invalid` dönerse:

```bash
xcrun notarytool log SUBMISSION_ID \
  --apple-id "APPLE_ID_EMAILIN" \
  --team-id "TEAM_ID" \
  --password "xxxx-xxxx-xxxx-xxxx"
```

Yaygın hatalar:
- **"The binary is not signed"**: İç binary'lerden biri imzalanmamış
- **"The signature does not include a secure timestamp"**: `--options runtime` flag'i eksik
- **"The executable does not have the hardened runtime enabled"**: `--options runtime` ekle

---

## Adım 5: Stapling (Bilet Yapıştırma)

Stapling, notarization biletini DMG'nin içine gömer. Bu sayede kullanıcı DMG'yi açarken macOS internet'e bağlanmadan doğrulama yapabilir.

```bash
xcrun stapler staple dist/ActivityWatch.dmg
```

Beklenen çıktı:
```
The staple and validate action worked!
```

---

## Adım 6: Son Doğrulama

```bash
# Gatekeeper doğrulaması (en kesin test)
spctl -a -t open --context context:primary-signature -v dist/ActivityWatch.dmg
```

Beklenen çıktı:
```
dist/ActivityWatch.dmg: accepted
source=Notarized Developer ID
```

Bu çıktıyı gördüysen DMG herhangi bir Mac'te uyarısız açılacaktır.

---

## Tek Komutta Tüm Süreç

```bash
export APPLE_PERSONALID="Developer ID Application: Duzgun ilaslan (9676F6G9LC)"
export APPLE_ID="duzgun@onedocs.com"
export APPLE_TEAM_ID="9676F6G9LC"
export APPLE_APP_PASSWORD="xxxx-xxxx-xxxx-xxxx"

# 1. Build (signed)
make dist/ActivityWatch.app

# 2. DMG oluştur + imzala
make dist/ActivityWatch.dmg
codesign --sign "$APPLE_PERSONALID" dist/ActivityWatch.dmg

# 3. Notarize + staple
xcrun notarytool submit dist/ActivityWatch.dmg \
  --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" \
  --password "$APPLE_APP_PASSWORD" --wait
xcrun stapler staple dist/ActivityWatch.dmg

# 4. Doğrula
spctl -a -t open --context context:primary-signature -v dist/ActivityWatch.dmg
```

---

## Credential'ları Güvenli Sakla

Her seferinde şifre girmemek için Keychain'e profil kaydet:

```bash
xcrun notarytool store-credentials "activitywatch-notarize" \
  --apple-id "duzgun@onedocs.com" \
  --team-id "9676F6G9LC" \
  --password "xxxx-xxxx-xxxx-xxxx"
```

Sonra notarization'da profil adını kullan:

```bash
xcrun notarytool submit dist/ActivityWatch.dmg \
  --keychain-profile "activitywatch-notarize" \
  --wait
```

---

## Sertifika Yönetimi

### Sertifika Süresi
- Developer ID sertifikaları **5 yıl** geçerlidir
- Süre dolmadan yenile, yoksa imzalı uygulamalar çalışmaya devam eder ama yeni build imzalayamazsın

### Sertifikayı Başka Mac'e Taşıma
```bash
# Kaynak Mac'te: sertifika + key'i .p12 olarak export et
# (Keychain Access → sertifikaya sağ tıkla → Export → .p12 formatı)

# Hedef Mac'te: .p12'yi import et
security import certificate.p12 -k ~/Library/Keychains/login.keychain-db
```

### Sertifikayı İptal Etme
- [developer.apple.com](https://developer.apple.com/account/resources/certificates/list) → Certificates → Revoke
- İptal edilen sertifika ile imzalanmış uygulamalar **çalışmaya devam eder**
- Ama yeni build'ler imzalanamaz

---

## Bu Projede Kullanılan Değerler

| Parametre | Değer |
|-----------|-------|
| Sertifika | `Developer ID Application: Duzgun ilaslan (9676F6G9LC)` |
| Team ID | `9676F6G9LC` |
| Apple ID | `duzgun@onedocs.com` |
| Bundle ID | `net.activitywatch.ActivityWatch` |
