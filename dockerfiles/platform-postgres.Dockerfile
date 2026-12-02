FROM postgres:15-alpine
COPY infra/database/schema/*.sql /docker-entrypoint-initdb.d/
COPY infra/platform/003_production_seed.sql /docker-entrypoint-initdb.d/003_seed_data.sql
