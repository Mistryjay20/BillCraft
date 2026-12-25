# BillCraft — Supabase Cloud PostgreSQL Backup, Restore & Migration Guide

## 1. Supabase Cloud PostgreSQL Readiness Standards
- **Authoritative Database:** Supabase Cloud PostgreSQL 15+ (managed service — do not deploy a separate self-hosted PostgreSQL server for production).
- **Migration Sequence:** `0001_initial_schema` → `0002_phase2_indexes` → `0003_phase3_master_data` → `0004_phase8_quotation_lifecycle` → `0005_phase9_payments_reporting` (25 application tables + `alembic_version`).
- **Migration Compatibility:** All 5 Alembic revisions use standard PostgreSQL types (`UUID`, `JSONB`, `Numeric`, `DateTime(timezone=True)`), indexes, and foreign keys in `public` with zero superuser-only operations or custom `CREATE EXTENSION` statements.
- **Connection Strategy:**
  - **Application Runtime (`DATABASE_URL`):** Supports Supabase **Supavisor Transaction Pooler (`:6543`)** with `sslmode=require`, `prepare_threshold=None`, `NullPool`, and omitted startup `options`, OR Direct/Session Pooler (`:5432`) with SQLAlchemy pooling.
  - **Alembic Migrations (`DIRECT_DATABASE_URL`):** Always point `DIRECT_DATABASE_URL` to Supabase's **Direct or Session Pooler (`:5432`)** with `sslmode=require` — never run DDL migrations through transaction pooler port `6543`.
  - **Safety Rule:** Always test migrations against a **separate Supabase staging/test project** first. Never run destructive resets against a production Supabase database.

---

## 2. Backup Strategy (Managed + Off-Site Logical Verification)

### A. Supabase Managed Backups & Point-in-Time Recovery (PITR)
- Enable **Daily Automated Backups** (and **Point-in-Time Recovery (PITR)** on Pro+ plans) in **Supabase Dashboard → Database → Backups**.
- Coordinate Supabase Storage object retention with DB backups so `document_files` rows remain consistent with private bucket objects.

### B. Portable Logical Backup (`pg_dump` via Direct/Session URI)
For pre-migration snapshots or off-site archival, run `/scripts/backup_postgres.sh` against your Supabase **Direct/Session URI** (port `5432`, `sslmode=require`):
```bash
DATABASE_URL="postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require" \
  ./scripts/backup_postgres.sh /var/backups/billcraft
```
This produces:
- `/var/backups/billcraft/billcraft_<UTC_TIMESTAMP>.dump` (custom-format compressed dump, `--no-owner --no-privileges`)
- `/var/backups/billcraft/billcraft_<UTC_TIMESTAMP>.dump.sha256` (SHA-256 checksum)

---

## 3. Non-Destructive Restore & Verification Procedure

Always restore first into a **separate non-production Supabase test project** or isolated test PostgreSQL database using `/scripts/restore_postgres.sh`:

1. **Verify checksum and restore into a clean test database:**
   ```bash
   TARGET_DATABASE_URL="postgresql://postgres.<test-project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require" \
     ./scripts/restore_postgres.sh /var/backups/billcraft/billcraft_<UTC_TIMESTAMP>.dump
   ```
   *(For Supabase managed databases where the database name is `postgres`, double-check `<test-project-ref>` carefully before executing and never pass production credentials into test scripts.)*
2. **Validate restored schema and row counts:**
   ```bash
   psql "$TARGET_DATABASE_URL" \
     -c "SELECT version_num FROM alembic_version;" \
     -c "SELECT count(*) AS orgs FROM organizations;" \
     -c "SELECT count(*) AS invoices FROM invoices;" \
     -c "SELECT count(*) AS payments FROM invoice_payments;"
   ```

---

## 4. Prior Local Verification & Pending Cloud Verification
- **Local PostgreSQL 15.20 Verification (Completed earlier in Phase 10):** Verified `/scripts/backup_postgres.sh` + `/scripts/restore_postgres.sh` against a separate verification DB (`billcraft_restore_verify`): `sha256sum -c` OK, all 26 public tables (`25` ORM + `alembic_version`) and row counts matched at revision `0005_phase9_payments_reporting`.
- **Live Supabase Cloud Migration & Backup Verification (Pending Separate Test Project):** Run `alembic upgrade head` and backup/restore verification against a dedicated **non-production Supabase test project** before production cutover.

---

## 5. Migration Rollback Strategy
Every Alembic revision (`0001`–`0005`) implements `downgrade()`. Always capture a Supabase backup / `pg_dump` snapshot **before** running `alembic upgrade head`:
```bash
cd backend && alembic downgrade 0004_phase8_quotation_lifecycle
```
*(Note: Downgrading `0005_phase9_payments_reporting` drops `invoice_payments`; prefer Supabase PITR / pre-deploy backup restore if post-upgrade payments have already been recorded.)*
