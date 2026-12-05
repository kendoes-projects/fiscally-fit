#!/bin/bash
# Creates Unraid Docker templates for Fiscally Fit (fiscallyfit-db, fiscally-fit, fiscallyfit-backup)
# from the values in /mnt/user/appdata/fiscally-fit/.env, so each container gets
# the normal "Edit" form in the Docker tab.
set -euo pipefail

APP_DIR="${APP_DIR:-/mnt/user/appdata/fiscally-fit}"
OUT="${OUT:-/boot/config/plugins/dockerMan/templates-user}"
NET="${NET:-fiscallyfit}"

[ -f "$APP_DIR/.env" ] || { echo "No .env in $APP_DIR"; exit 1; }
set -a; . "$APP_DIR/.env"; set +a

: "${DB_PASSWORD:?DB_PASSWORD missing from .env}"
: "${APP_SECRET:?APP_SECRET missing from .env}"
DATA_DIR="${DATA_DIR:-$APP_DIR}"
PORT="${PORT:-8282}"
TZ="${TZ:-America/New_York}"
SYNC_HOUR="${SYNC_HOUR:-6}"
SYNC_MINUTE="${SYNC_MINUTE:-0}"
COOKIE_SECURE="${COOKIE_SECURE:-false}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
ICON="${ICON:-https://raw.githubusercontent.com/kendoes-projects/fiscally-fit/main/frontend/public/icon-512.png}"

mkdir -p "$OUT"

cat > "$OUT/my-fiscallyfit-db.xml" <<EOF
<?xml version="1.0"?>
<Container version="2">
  <Name>fiscallyfit-db</Name>
  <Repository>postgres:16-alpine</Repository>
  <Registry>https://hub.docker.com/_/postgres</Registry>
  <Network>${NET}</Network>
  <MyIP/>
  <Shell>sh</Shell>
  <Privileged>false</Privileged>
  <Overview>Fiscally Fit database (PostgreSQL 16). Start this before fiscally-fit.</Overview>
  <Category>Tools:</Category>
  <WebUI/>
  <Icon>https://raw.githubusercontent.com/walkxcode/dashboard-icons/main/png/postgres.png</Icon>
  <ExtraParams>--restart=unless-stopped</ExtraParams>
  <PostArgs/>
  <Config Name="Database files" Target="/var/lib/postgresql/data" Default="${DATA_DIR}/db" Mode="rw" Description="Where the database lives. Don't change this once there's data in it." Type="Path" Display="always" Required="true" Mask="false">${DATA_DIR}/db</Config>
  <Config Name="POSTGRES_DB" Target="POSTGRES_DB" Default="fiscallyfit" Mode="" Description="" Type="Variable" Display="advanced" Required="true" Mask="false">fiscallyfit</Config>
  <Config Name="POSTGRES_USER" Target="POSTGRES_USER" Default="fiscallyfit" Mode="" Description="" Type="Variable" Display="advanced" Required="true" Mask="false">fiscallyfit</Config>
  <Config Name="POSTGRES_PASSWORD" Target="POSTGRES_PASSWORD" Default="" Mode="" Description="Only used when the database is first created. Changing it here won't change the existing password." Type="Variable" Display="always" Required="true" Mask="true">${DB_PASSWORD}</Config>
  <Config Name="TZ" Target="TZ" Default="America/New_York" Mode="" Description="" Type="Variable" Display="always" Required="false" Mask="false">${TZ}</Config>
</Container>
EOF

cat > "$OUT/my-fiscally-fit.xml" <<EOF
<?xml version="1.0"?>
<Container version="2">
  <Name>fiscally-fit</Name>
  <Repository>${IMAGE:-ghcr.io/kendoes-projects/fiscally-fit:latest}</Repository>
  <Registry/>
  <Network>${NET}</Network>
  <MyIP/>
  <Shell>sh</Shell>
  <Privileged>false</Privileged>
  <Overview>Fiscally Fit finance app (API + web UI). Image from GitHub (or built locally from ${APP_DIR}).</Overview>
  <Category>Productivity:</Category>
  <WebUI>http://[IP]:[PORT:8282]/</WebUI>
  <Icon>${ICON}</Icon>
  <ExtraParams>--restart=unless-stopped</ExtraParams>
  <PostArgs/>
  <Config Name="Web UI port" Target="8282" Default="8282" Mode="tcp" Description="Port on the server for the web UI." Type="Port" Display="always" Required="true" Mask="false">${PORT}</Config>
  <Config Name="DATABASE_URL" Target="DATABASE_URL" Default="" Mode="" Description="Connection to fiscallyfit-db. The password must match fiscallyfit-db's." Type="Variable" Display="advanced" Required="true" Mask="true">postgresql+psycopg://fiscallyfit:${DB_PASSWORD}@fiscallyfit-db:5432/fiscallyfit</Config>
  <Config Name="APP_SECRET" Target="APP_SECRET" Default="" Mode="" Description="Encrypts the SimpleFIN connection. Changing it means reconnecting SimpleFIN." Type="Variable" Display="advanced" Required="true" Mask="true">${APP_SECRET}</Config>
  <Config Name="TZ" Target="TZ" Default="America/New_York" Mode="" Description="" Type="Variable" Display="always" Required="false" Mask="false">${TZ}</Config>
  <Config Name="Sync hour" Target="SYNC_HOUR" Default="6" Mode="" Description="Daily SimpleFIN sync hour (0-23, local time)." Type="Variable" Display="always" Required="false" Mask="false">${SYNC_HOUR}</Config>
  <Config Name="Sync minute" Target="SYNC_MINUTE" Default="0" Mode="" Description="" Type="Variable" Display="always" Required="false" Mask="false">${SYNC_MINUTE}</Config>
  <Config Name="COOKIE_SECURE" Target="COOKIE_SECURE" Default="false" Mode="" Description="Set to true only behind HTTPS." Type="Variable" Display="always" Required="false" Mask="false">${COOKIE_SECURE}</Config>
</Container>
EOF

cat > "$OUT/my-fiscallyfit-backup.xml" <<EOF
<?xml version="1.0"?>
<Container version="2">
  <Name>fiscallyfit-backup</Name>
  <Repository>postgres:16-alpine</Repository>
  <Registry>https://hub.docker.com/_/postgres</Registry>
  <Network>${NET}</Network>
  <MyIP/>
  <Shell>sh</Shell>
  <Privileged>false</Privileged>
  <Overview>Nightly Fiscally Fit database backup (3 AM), kept for KEEP_DAYS days.</Overview>
  <Category>Backup:</Category>
  <WebUI/>
  <Icon>https://raw.githubusercontent.com/walkxcode/dashboard-icons/main/png/postgres.png</Icon>
  <ExtraParams>--restart=unless-stopped --entrypoint /bin/sh</ExtraParams>
  <PostArgs>/backup.sh</PostArgs>
  <Config Name="Backups folder" Target="/backups" Default="${DATA_DIR}/backups" Mode="rw" Description="Where the daily .sql.gz dumps go." Type="Path" Display="always" Required="true" Mask="false">${DATA_DIR}/backups</Config>
  <Config Name="Backup script" Target="/backup.sh" Default="${APP_DIR}/backup.sh" Mode="ro" Description="" Type="Path" Display="advanced" Required="true" Mask="false">${APP_DIR}/backup.sh</Config>
  <Config Name="PGHOST" Target="PGHOST" Default="fiscallyfit-db" Mode="" Description="" Type="Variable" Display="advanced" Required="true" Mask="false">fiscallyfit-db</Config>
  <Config Name="PGUSER" Target="PGUSER" Default="fiscallyfit" Mode="" Description="" Type="Variable" Display="advanced" Required="true" Mask="false">fiscallyfit</Config>
  <Config Name="PGDATABASE" Target="PGDATABASE" Default="fiscallyfit" Mode="" Description="" Type="Variable" Display="advanced" Required="true" Mask="false">fiscallyfit</Config>
  <Config Name="PGPASSWORD" Target="PGPASSWORD" Default="" Mode="" Description="Must match fiscallyfit-db's password." Type="Variable" Display="advanced" Required="true" Mask="true">${DB_PASSWORD}</Config>
  <Config Name="TZ" Target="TZ" Default="America/New_York" Mode="" Description="" Type="Variable" Display="always" Required="false" Mask="false">${TZ}</Config>
  <Config Name="Days to keep" Target="KEEP_DAYS" Default="14" Mode="" Description="" Type="Variable" Display="always" Required="false" Mask="false">${BACKUP_KEEP_DAYS}</Config>
</Container>
EOF

chmod 600 "$OUT"/my-fiscallyfit-*.xml 2>/dev/null || true
echo "Wrote:"
ls -1 "$OUT"/my-fiscallyfit-*.xml
