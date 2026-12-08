# My-Instant 3D Quote

![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)
![Status](https://img.shields.io/badge/Status-Active%20Development-orange)
![Python](https://img.shields.io/badge/Python-3.13-blue)
![React](https://img.shields.io/badge/React-19-blue)

**An open-source, self-hosted instant quotation platform for FDM 3D printing.** Developed by [MyMachines](https://my-machines.com).

Upload an STL, inspect and orient the model, and get an estimate based on real
slicing and configurable production costs. The quotation flow is free and
anonymous, with no mandatory registration.

## Features

### Quotation engine

- Bounded STL uploads and geometry analysis, with an interactive Three.js viewer.
- Manual rotation, lay-on-face orientation and automatic selection of a compatible printer.
- Real OrcaSlicer slicing for print time and filament consumption.
- Configurable production costs, risk-adjusted prices, commercial margins and a minimum order value. The API keeps internal cost inputs private.

### Administration

The protected operator panel shares System, Light and Dark appearance modes with
the quotation interface. It includes a Dashboard, editors for Machines,
Materials, Print Profiles and Pricing, Integrations monitoring, commercial
Analytics, Storage monitoring and preferences, Configuration History, and
Security and audit reporting. [Administration guide](docs/ADMINISTRATION.md)

### Optional managed configuration

JSON-only installations remain supported and are the default. Managed mode adds
structured editors, a shared draft, validation, immutable revisions, atomic
activation, rollback, and protected import and export. The profile library
retains immutable OrcaSlicer profile versions and supports controlled calibration
of compatible combinations. An in-progress estimate keeps the technical and
commercial inputs it pinned when it started.

Active revisions control quote inputs such as the catalogue, pricing and
profile selections. Revisions can also record proposed analytics and storage
settings. Operators apply those settings through deployment configuration, which
also controls private paths, credentials and feature gates.
[Configuration management](docs/CONFIGURATION_MANAGEMENT.md) · [Print profiles](docs/PRINT_PROFILE_MANAGEMENT.md)

### Optional commercial features

- Private estimate snapshots and voluntary requests for an estimate by email or a manufacturing quotation.
- Transactional retention of the exact authorized STL for an explicit manufacturing request.
- Private delivery of retained manufacturing STLs as Odoo opportunity
  attachments, pending integrated acceptance and deployment.
- An Odoo 18 Community CRM addon and a dedicated private delivery worker with idempotent delivery, retries and receipt reconciliation.
- Transactional email through the native Odoo mail queue.
- Privacy-aware first-party analytics with separate consent for measurement and approved campaign attribution.

The default development setup leaves these features disabled. Commercial forms
and analytics collection are supported as opt-in development previews with
synthetic data. Production gates remain in place. Private CRM delivery and
transactional email have separate provisioning and activation requirements.
[Commercial requests](docs/COMMERCIAL_REQUESTS.md) · [Commercial delivery](docs/COMMERCIAL_DELIVERY.md)

## Architecture

```mermaid
flowchart LR
    Quote["Public quotation interface"] --> Gateway["Nginx gateway"]
    Admin["Protected administration interface"] --> Gateway
    Gateway --> API["FastAPI backend"]
    API --> Geometry["Geometry analysis and printer selection"]
    Geometry --> Slicer["OrcaSlicer"]
    Slicer --> Pricing["Pricing engine"]
    API --> Config["Optional versioned configuration and profile library"]
    API --> Storage["Private SQLite stores"]
    Worker["Optional private delivery worker"] -->|Outbox and receipts| Storage
    Worker -->|Scoped RPC| Odoo["Optional Odoo CRM and mail integration"]
```

Nginx serves the React, TypeScript and Vite frontend and forwards same-origin
API requests to FastAPI. The worker holds the Odoo credentials and handles RPC
outside the quotation request. [Architecture](docs/ARCHITECTURE.md) · [API contracts](docs/API_CONTRACTS.md)

## Getting started

Install Git, Docker and Docker Compose on an AMD64 (x86-64) or ARM64 machine.
CI builds and tests natively on both architectures. The backend image verifies
the matching pinned OrcaSlicer artifact during the build.

Use native Linux with Docker Engine and Compose v2, or Windows with WSL 2
and Docker Desktop WSL integration enabled for the development distribution.
In WSL, clone into the Linux filesystem and run Git and Compose there. VS
Code is optional. For a Windows installation, open the repository through
its WSL extension so the editor uses the Linux tools and paths.

The Compose build supplies Python 3.13, Node.js 24 and OrcaSlicer 2.4.2.
The [backend Dockerfile](backend/Dockerfile) selects the official AppImage
for the target architecture and verifies its SHA-256 before extraction.
Use Python 3.13 and Node.js 24 for direct development outside those images.
Run `python3 -B scripts/resource_preflight.py` from the checkout to survey
resources, then budget the build using the
[development resource guide](docs/DEVELOPMENT_RESOURCES.md).

On a trusted local development machine, clone and start the default Compose stack.

```sh
git clone https://github.com/EdgarMata/mymachines-3d-quote.git
cd mymachines-3d-quote
docker compose up -d --build
```

| Local service | Address |
| --- | --- |
| Quotation interface | [http://localhost:8080](http://localhost:8080) |
| Backend API documentation | [http://localhost:8000/docs](http://localhost:8000/docs) |

Run `docker compose down` when you finish. The default stack leaves
administration disabled and starts with the versioned demo configuration.
A fresh default checkout requires no private environment file. For a
private local administration preview, follow
the operator provisioning guide. Managed configuration and its profile
library have separate bootstrap and initialization steps. [Administration](docs/ADMINISTRATION.md#operator-provisioning) · [Configuration bootstrap](docs/CONFIGURATION_MANAGEMENT.md#operator-bootstrap) · [Profile initialization](docs/PRINT_PROFILE_MANAGEMENT.md#initialization-activation-and-recovery)

### Development and production configuration

The default stack reads `config/printing.json`, bundled profiles and
`config/pricing.demo.json`. Demonstration prices are illustrative. Production
requires approved private pricing and a qualified deployment configuration.
Interactive API documentation and legacy upload and slice routes default to
disabled in production. Private ingress and trusted HTTPS proxy configuration
require qualification before enabling administration.
[Commercial configuration](docs/COMMERCIAL_CONFIGURATION.md) · [Deployment guide](docs/DEPLOYMENT.md)

### Storage and operational defaults

| Limit | Default |
| --- | ---: |
| Individual STL upload | 50 MiB |
| Input triangles | 1,000,000 |
| Automatic estimate quantity | 100 |
| Aggregate retained manufacturing STL payloads | 256 MiB |
| Commercial SQLite main-file budget | 512 MiB |
| Manufacturing file retention | 90 days |

Explicit deployment settings can override these defaults. The SQLite
main-file budget limits database pages. Filesystem capacity planning must also
allow for journals, temporary files and backups.
[Storage and security administration](docs/STORAGE_AND_SECURITY_ADMINISTRATION.md)

## Project structure

| Path | Purpose |
| --- | --- |
| `frontend/` | Quotation interface, administration panel, Nginx configuration and frontend tests |
| `backend/` | FastAPI application, slicer integration, private delivery worker and backend tests |
| `config/` and `profiles/` | Printing catalogue, demonstration prices and baseline slicer profiles |
| `odoo_addons/my_3d_quote/` | Odoo 18 Community CRM and transactional email addon |
| `docker-compose.yml`, `docker-compose.prod.yml` and `docker-compose.delivery.yml` | Development stack, production configuration and optional delivery overlay |
| `.github/workflows/` | Multi-architecture CI, manual ARM64 qualification and separately approved image publication |
| `docs/` and `third_party/` | Project documentation and bundled third-party licensing and source information |

## Status and roadmap

The quotation engine and optional commercial features are implemented. The
MM-011A through MM-011F administration milestones are complete at development
level and have passed local and CI validation. Production remains on the
previously approved private deployment. The consolidated administration
deployment and public release still require qualification and approval.
Build and qualify deployment candidates on independent native ARM64
infrastructure. [Private deployment qualification](docs/MM011G_DEPLOYMENT_QUALIFICATION.md#mm-011g2c-off-host-arm64-qualification)

| Milestone | Status or scope |
| --- | --- |
| Core quotation engine | Implemented and available in the private deployment |
| Commercial foundation and optional integrations | Implemented, with separate deployment and activation requirements |
| MM-011A–MM-011F | Protected administration development complete |
| MM-011G | Consolidated private deployment qualification pending |
| MM-012 | Real costs, pricing and commercial policy, including VAT |
| MM-013 | Commercial pilot |
| MM-014 | Public launch |
| MM-015 | Future online ordering and payments |

Estimated prices can require technical review before manufacturing.
[Roadmap](docs/ROADMAP.md) · [Project status and validation history](docs/PROJECT_STATUS.md)

## Documentation

| Topic | Guides |
| --- | --- |
| Architecture and API | [Architecture](docs/ARCHITECTURE.md) · [API contracts](docs/API_CONTRACTS.md) |
| Installation and deployment | [Deployment](docs/DEPLOYMENT.md) · [Abuse protection](docs/ABUSE_PROTECTION.md) |
| Commercial settings and requests | [Commercial configuration](docs/COMMERCIAL_CONFIGURATION.md) · [Commercial foundation](docs/COMMERCIAL_FOUNDATION.md) · [Commercial requests](docs/COMMERCIAL_REQUESTS.md) |
| Administration and configuration | [Administration](docs/ADMINISTRATION.md) · [Configuration management](docs/CONFIGURATION_MANAGEMENT.md) · [Print profile management](docs/PRINT_PROFILE_MANAGEMENT.md) |
| Integrations | [Odoo integration](docs/ODOO_INTEGRATION.md) · [Commercial delivery](docs/COMMERCIAL_DELIVERY.md) · [Transactional email](docs/TRANSACTIONAL_EMAIL.md) |
| Analytics, storage and security | [Commercial analytics](docs/COMMERCIAL_ANALYTICS.md) · [Storage, security and audit](docs/STORAGE_AND_SECURITY_ADMINISTRATION.md) · [Temporary storage](docs/TEMPORARY_STORAGE.md) |
| Planning and evidence | [Roadmap](docs/ROADMAP.md) · [Project status](docs/PROJECT_STATUS.md) |
| Development resources | [Resource preflight and artifact handling](docs/DEVELOPMENT_RESOURCES.md) |

## Contributing

Contributions, ideas and bug reports are welcome. Use synthetic models and
demonstration prices when sharing reproduction cases. See the repository working
agreement and open an issue for bugs or proposals.
[Working agreement](AGENTS.md) · [GitHub Issues](https://github.com/EdgarMata/mymachines-3d-quote/issues)

## License

This project is licensed under the **GNU Affero General Public License v3.0
(AGPL-3.0)**. Third-party components retain their respective licenses.
[License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## Acknowledgements

This project builds on the work of the OrcaSlicer, FastAPI, Trimesh, Three.js,
React and Vite communities.
[OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) · [FastAPI](https://fastapi.tiangolo.com/) · [Trimesh](https://trimesh.org/) · [Three.js](https://threejs.org/) · [React](https://react.dev/) · [Vite](https://vite.dev/)

## About MyMachines

MyMachines develops open-source machines, software and tools for digital
manufacturing. Our goal is to make manufacturing technology more accessible,
understandable, repairable and reliable.

**It simply works.**

[my-machines.com](https://my-machines.com)
