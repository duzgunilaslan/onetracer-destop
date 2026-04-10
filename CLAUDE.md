# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ActivityWatch is a free, open-source, privacy-focused automated time tracker. This repository is a **meta-package** that bundles core components as **git submodules**. Individual components live in their own repos under the ActivityWatch GitHub org.

## Build Commands

Prerequisites: Python 3.8+, Node.js 16+, Rust stable, Poetry. Use a Python virtualenv.

```bash
git submodule update --init --recursive   # initialize all submodules
make build                                 # full build (all submodules + web UI)
make test                                  # run tests across all testable submodules
make test-integration                      # integration tests (pytest on aw-server)
make lint                                  # lint all lintable submodules
make typecheck                             # type check all typecheckable submodules
make package                               # create distributable packages
make clean                                 # remove build/dist dirs
make clean_all                             # clean including all submodules
```

Individual submodule work:
```bash
make -C <submodule> build                  # build a single submodule
make -C <submodule> test                   # test a single submodule
cd <submodule> && poetry run make test     # for submodules with pyproject.toml
```

### Build Environment Variables

- `TAURI_BUILD=true` — use Tauri UI instead of Qt (changes which submodules are included)
- `SKIP_SERVER_RUST=true` — skip building the Rust server
- `AW_EXTRAS=true` — include aw-notify and aw-watcher-input
- `SKIP_WEBUI=true` — skip web UI rebuild
- `RELEASE=false` — build in debug mode (default is release)

## Architecture

```
aw-qt (or aw-tauri)        Desktop manager / system tray
├── aw-server              Python REST API server (Flask), stores events in DB
│   └── aw-webui           Web dashboard (bundled with server)
├── aw-watcher-window      Tracks active window/app
├── aw-watcher-afk         Tracks keyboard/mouse activity (AFK detection)
├── aw-notify              Notifications (optional, Rust)
└── aw-watcher-input       Raw input events (optional)

aw-server-rust             Rust server alternative (includes aw-sync for data sync)
aw-core                    Shared Python core library (data models, transforms)
aw-client                  Python client library for writing watchers/clients
awatcher                   Linux Wayland-compatible window watcher
```

**Two server implementations** exist: `aw-server` (Python/Flask, current default) and `aw-server-rust` (Rust, future default). Both expose the same REST API and serve the web UI.

**Two desktop UI options**: `aw-qt` (PyQt, default) and `aw-tauri` (Tauri/Rust/web, alternative). The `TAURI_BUILD` flag switches between them and changes which submodules get built.

Watchers send "heartbeat" events to the server via the REST API. The server merges overlapping heartbeats and stores events in per-bucket databases.

## Submodule Layout

All submodules are defined in `.gitmodules` and point to `github.com/ActivityWatch/*`. The default Qt build includes: aw-core, aw-client, aw-qt, aw-server, aw-server-rust, aw-watcher-afk, aw-watcher-window.

## Commit Style

Follow [Conventional Commits](https://www.conventionalcommits.org/): `<type>[scope]: <description>`
Types: `feat, fix, chore, ci, docs, style, refactor, perf, test`

## CI

GitHub Actions runs builds on Ubuntu, Windows, macOS (x86 + ARM). The main workflow (build.yml) builds, tests, and packages for all platforms. Tauri builds run in a separate workflow (build-tauri.yml).
