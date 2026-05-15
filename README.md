# Loan Portfolio Analytics Platform

> Stajyer Değerlendirme Projesi — Data Warehouse & Analytics Platform  
> Segmentler: Bireysel Krediler (25,430) · Ticari Krediler (4,440) · Toplam: ₺2.14B portföy

---

## İçindekiler

1. [Mimari](#mimari)
2. [Servisler](#servisler)
3. [Kurulum](#kurulum)
4. [API Dokümantasyonu](#api-dokümantasyonu)
5. [ETL Pipeline](#etl-pipeline)
6. [Kullanıcı Rolleri (RBAC)](#kullanıcı-rolleri)
7. [Veri Kalitesi Bulguları](#veri-kalitesi-bulguları)
8. [Proje Yapısı](#proje-yapısı)

---

## Mimari

```
CSV Sources / Core Banking
       │
       ▼
┌─────────────┐     ┌──────────────┐     ┌──────────────┐
│   Airflow   │────▶│  PostgreSQL  │────▶│  ClickHouse  │
│  (ETL DAGs) │     │ (Operational)│     │ (Data Whouse)│
└─────────────┘     └──────┬───────┘     └──────┬───────┘
                           │                    │
                    ┌──────▼───────────────────▼──────┐
                    │      Rust Backend (Actix-web)    │
                    │  REST API · JWT Auth · RBAC      │
                    └──────────────────┬──────────────┘
                                       │
                              ┌────────▼────────┐
                              │  React Frontend  │
                              │ (Vite + Recharts)│
                              └─────────────────┘
```

### Teknoloji Yığını

| Katman | Teknoloji | Neden? |
|--------|-----------|--------|
| Backend | **Rust / Actix-web** | Yüksek performans, tip güvenliği, düşük bellek kullanımı |
| ORM | **SQLx** (async) | Derleme zamanı SQL doğrulama |
| Operasyonel DB | **PostgreSQL 16** | ACID, SCD Type 2, zengin SQL |
| Analitik DW | **ClickHouse 24** | Kolonar depolama, OLAP sorgularında 10-100x hız |
| ETL | **Apache Airflow 2.9** | DAG tabanlı bağımlılık yönetimi, yeniden deneme |
| Frontend | **React + Recharts** | İnteraktif portföy dashboard'u |
| Auth | **JWT + bcrypt** | Stateless, şifreler hash'lenir |
| Konteyner | **Docker Compose** | Tek komutla tam ortam |

---

## Servisler

| Servis | Port | URL |
|--------|------|-----|
| React Frontend | 3000 | http://localhost:3000 |
| Rust Backend API | 8080 | http://localhost:8080 |
| Airflow UI | 8090 | http://localhost:8090 |
| PostgreSQL | 5432 | — |
| ClickHouse HTTP | 8123 | http://localhost:8123 |
| Prometheus | 9090 | http://localhost:9090 |

---

## Kurulum

### Ön Gereksinimler

- Docker ≥ 24 ve Docker Compose v2
- 8 GB RAM (ClickHouse + Airflow için)

### Adımlar

```bash
# 1. Repoyu klonla
git clone https://github.com/your-org/loan-platform.git
cd loan-platform

# 2. Ortam değişkenlerini ayarla
cp .env.example .env
# .env dosyasını düzenle: tüm 'changeme_*' değerlerini değiştir

# 3. Kaynak CSV dosyalarını yerleştir
mkdir -p data/sources
cp /path/to/*.csv data/sources/

# 4. Servisleri başlat
docker compose up -d

# 5. Airflow'da ETL DAG'ını manuel çalıştır (ilk yükleme)
docker compose exec airflow-webserver \
  airflow dags trigger loan_portfolio_etl

# 6. Frontend'e git
open http://localhost:3000
```

### Varsayılan Kullanıcılar

Uygulama ilk başladığında seed kullanıcıları oluşturulur.  
`.env` dosyasındaki şifreleri migration çalıştırmadan önce değiştirin.

| Kullanıcı | Rol | Yetki | Varsayılan Şifre |
|-----------|-----|-------|------------------|
| `admin` | Admin | Tüm erişim + kullanıcı yönetimi | `Admin@1234` |
| `analyst` | NormalUser | Kendi tenant verisi + raporlar | `Analyst@1234` |
| `auditor` | Guest | Sadece okuma | `Auditor@1234` |

---

## API Dokümantasyonu

Swagger UI: `http://localhost:8080/swagger-ui` (OpenAPI 3.0)

### Kimlik Doğrulama

```bash
curl -X POST http://localhost:8080/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"Admin@1234"}'

# Yanıt:
# {"token":"eyJ...","role":"admin","username":"admin"}

export TOKEN="eyJ..."
```

### Temel Endpoint'ler

```bash
# Portföy özeti
curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:8080/api/portfolio/summary

# Kredi listesi (sayfalı)
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8080/api/portfolio/loans?segment=commercial&page=1&page_size=20"

# DPD yaşlandırma raporu
curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:8080/api/portfolio/delinquency

# Ödeme planı
curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:8080/api/payments/LN-000001

# Veri kalitesi raporu (sadece admin)
curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:8080/api/dq/report

# Sağlık kontrolü (token gerektirmez)
curl http://localhost:8080/health
```

---

## ETL Pipeline

```
extract → validate → [branch: critical DQ?] → transform → load_pg → load_ch → snapshot
                              │
                        notify_dq_failure
```

### Airflow DAG: `loan_portfolio_etl`

- **Zamanlama:** Her gün 03:00 (UTC)
- **Yeniden deneme:** 2 kez, 5 dakika arayla
- **Kritik DQ hatası:** Pipeline durur, e-posta bildirimi gönderilir

### Veri Dönüşümleri

| İşlem | Detay |
|-------|-------|
| Tarih dönüşümü | `YYYYMMDD` integer → `DATE` |
| DPD bucket | Otomatik türetme (Current, 1-30, 31-60, ...) |
| Yinelenen satırlar | `loan_account_number` üzerinde `DISTINCT` |
| Eksik sütunlar | Segment'e özgü sütunlar diğer segment için `NULL` |
| Upsert | `ON CONFLICT (loan_account_number) DO UPDATE` |

---

## Kullanıcı Rolleri

| Yetki | Admin | NormalUser | Guest |
|-------|-------|------------|-------|
| Portföy özeti | ✓ | ✓ (tenant) | ✗ |
| Kredi listesi | ✓ | ✓ (tenant) | ✗ |
| DPD raporu | ✓ | ✓ | ✗ |
| DQ raporu | ✓ | ✗ | ✗ |
| Kullanıcı yönetimi | ✓ | ✗ | ✗ |
| Sağlık kontrolü | ✓ | ✓ | ✓ |

Multi-tenant mimaride her `NormalUser` yalnızca kendi `tenant_id`'sine ait verileri görebilir.

---

## Veri Kalitesi Bulguları

### Kritik (High Severity)

| Sorun | Etkilenen | Oran |
|-------|-----------|------|
| Bireysel: taksit sayısı tutarsızlığı | 16,383 | 64.4% |
| Ticari: taksit sayısı tutarsızlığı | 2,468 | 55.6% |

**Kök neden:** `grace_period_months` taksit numaralandırmasını kaydırıyor;  
yeniden yapılandırılmış kredilerde kayıt bölünmesi oluşuyor.

**Çözüm:** `paid + outstanding` yerine ödeme planı satır sayısı kullanılmalı.

### Orta (Medium Severity)

| Sorun | Etkilenen | Oran |
|-------|-----------|------|
| Ticari: sıfır faizli aktif bakiye | 1,970 | 44.4% |

**Kök neden:** `loan_product_type = 4` rotatif kredi/kredili mevduat; taksit faizi uygulanmıyor.  
**Çözüm:** Ürün boyutuna `product_class` alanı eklenmeli.

### Düşük (Low Severity)

- Bireysel ve ticari kredilerde eksik `internal_rating` / `external_rating` (<%1)
- `loan_closing_date` tüm aktif kredilerde NULL — **beklenen davranış**

---

## Proje Yapısı

```
loan_platform/
├── backend/                    # Rust / Actix-web
│   ├── src/
│   │   ├── main.rs             # Uygulama giriş noktası, route'lar
│   │   ├── models/mod.rs       # Serde + SQLx veri tipleri
│   │   ├── middleware/auth.rs  # JWT + Admin middleware
│   │   └── handlers/
│   │       ├── auth.rs         # POST /auth/login
│   │       ├── portfolio.rs    # GET /api/portfolio/*
│   │       ├── payments.rs     # GET /api/payments/:id
│   │       ├── dq.rs           # GET /api/dq/report
│   │       ├── admin.rs        # /api/admin/users CRUD
│   │       └── health.rs       # GET /health
│   ├── migrations/
│   │   └── 0001_initial_schema.sql
│   ├── Cargo.toml
│   └── Dockerfile
│
├── frontend/                   # React + Vite + TypeScript
│   ├── src/
│   │   ├── api/client.ts       # Typed API client
│   │   ├── components/         # Reusable UI bileşenleri
│   │   └── pages/              # Login, Dashboard, Loans, DQ, Admin
│   ├── nginx.conf
│   └── Dockerfile
│
├── etl/                        # Apache Airflow
│   ├── dags/
│   │   └── loan_portfolio_etl.py   # Ana DAG tanımı
│   └── scripts/
│       ├── extract.py          # CSV okuma + checksum
│       ├── validate.py         # DQ kontrolleri
│       ├── transform.py        # Temizleme + türetme
│       ├── load_postgres.py    # PostgreSQL upsert
│       └── load_clickhouse.py  # ClickHouse sync + snapshot
│
├── sql/
│   ├── postgres/
│   │   └── 001_schema.sql      # Tam PostgreSQL şeması + view'lar
│   └── clickhouse/
│       └── 001_warehouse_schema.sql  # ClickHouse fact/agg tabloları
│
├── docker-compose.yml          # Tüm servisler
├── .env.example                # Ortam değişkenleri şablonu
└── README.md
```

## 7. GitHub'a Yükleme (Değerlendirme Gerekliliği)

Değerlendirmenin %15'i commit geçmişi ve repo yapısına ayrılmıştır.

```bash
# 1. GitHub'da yeni public repository oluşturun
#    https://github.com/new  →  repo adı: loan-platform

# 2. Projeyi git'e ekleyin (anlamlı commit'lerle)
cd loan_platform/
git init
git add sql/ README.md docs/ .env.example .gitignore
git commit -m "feat: database schema (PostgreSQL + ClickHouse)"

git add etl/
git commit -m "feat: ETL pipeline - Airflow DAGs and Python tasks"

git add backend/
git commit -m "feat: Rust backend - Actix-web REST API with JWT auth"

git add frontend/
git commit -m "feat: React frontend - dashboard, loans, DQ, admin pages"

git add docker-compose.yml docker/
git commit -m "chore: Docker Compose - full stack containerization"

# 3. Remote ekleyip push edin
git remote add origin https://github.com/YOUR_USERNAME/loan-platform.git
git branch -M main
git push -u origin main
```

> **Not:** CSV kaynak dosyalarını commit etmeyin — `.gitignore` zaten `data/sources/*.csv` satırını içeriyor.

## 8. Mimari Diagram

`docs/architecture.svg` dosyasını tarayıcıda açın ya da GitHub'da doğrudan görüntüleyin.

Kapsanan bileşenler: Tüm servisler · Veri akışı · Servisler arası iletişim · Veritabanı yapıları · Kullanıcı etkileşim noktaları

## 9. Çoklu Kullanıcı (Multi-Tenant) Testi

Üç kullanıcı ile paralel erişimi doğrulamak için:

```bash
pip install requests
python3 docs/test_parallel_access.py
```

Beklenen çıktı:
- **admin** — tüm endpoint'ler 200, admin rotaları erişilebilir
- **analyst (NormalUser)** — kendi tenant verisi görünür, admin rotaları 403
- **auditor (Guest)** — sadece özet ve DPD raporu 200, diğerleri 403

