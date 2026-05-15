#!/bin/bash
# Creates multiple PostgreSQL databases on first container start.
# Referenced in docker-compose.yml as the init script.
# Databases: loan_platform (app) + airflow (Airflow metadata)

set -e
set -u

function create_db() {
    local db=$1
    echo "Creating database: $db"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
        SELECT 'CREATE DATABASE $db'
        WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$db')\gexec
        GRANT ALL PRIVILEGES ON DATABASE $db TO $POSTGRES_USER;
EOSQL
}

# Create airflow DB alongside the primary loan_platform DB
create_db "airflow"

# Create a dedicated Airflow user (optional, uses same password for simplicity)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'airflow') THEN
            CREATE USER airflow WITH PASSWORD '$POSTGRES_PASSWORD';
        END IF;
    END
    \$\$;
    GRANT ALL PRIVILEGES ON DATABASE airflow TO airflow;
EOSQL

echo "Database initialisation complete."
