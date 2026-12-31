#!/usr/bin/env bash
# Runs on the VPS (sent there by .github/workflows/deploy.yml): starts the uploaded version of the backend.
# <project>/shared/ holds .env (with the MySQL login), the photos and the secret key and is never replaced.
# When the new version does not answer, the one before it is started again.
set -euo pipefail

project=$1 archive=$2 release=$3 port=$4 host=$5 website=$6
name=gogocamping-backend
shared="$project/shared"
keep=3

problem() { echo "PROBLEM: $1"; exit 1; }

case "$project" in */frontend|*/gogocamping.in) problem "PROJECT_PATH is the folder of the website. Use a folder of its own, for example $HOME/htdocs/core.gogocamping.in";; esac
mkdir -p "$project" 2>/dev/null || problem "The user $(whoami) cannot write to PROJECT_PATH: $project"

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
if [ -s "$NVM_DIR/nvm.sh" ]; then set +eu; . "$NVM_DIR/nvm.sh"; set -eu; fi
export PATH="$HOME/.local/bin:$PATH"
command -v pm2 >/dev/null || problem "pm2 is not installed for the user $(whoami) on the VPS: npm install -g pm2"

python=
for p in python3.14 python3.13 python3.12 python3; do
  if command -v $p >/dev/null && $p -c 'import sys, ensurepip, venv; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then python=$p; break; fi
done
[ -n "$python" ] || problem "Python 3.12 or newer with venv is needed. As root on the VPS: apt install python3-venv"

answers() { curl -fsS -o /dev/null --max-time 10 -H "Host: $host" -H "X-Forwarded-Proto: https" "http://127.0.0.1:$port/api/rental/"; }
start() {
  pm2 delete "$name" >/dev/null 2>&1 || true
  (cd "$1" && pm2 start venv/bin/python --name "$name" --interpreter none --time -- -m gunicorn core.wsgi --bind "127.0.0.1:$port" --workers 2 --threads 4 --timeout 60) >/dev/null
  for _ in $(seq 1 15); do sleep 2; if answers; then return 0; fi; done
  return 1
}

if ! pm2 describe "$name" >/dev/null 2>&1 && (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
  problem "Port $port is already used by another program on the VPS. Set the repository variable APP_PORT to a free port."
fi

client=
for p in mysqlclient mariadb libmariadb; do if pkg-config --exists $p 2>/dev/null; then client=$p; fi; done
[ -n "$client" ] || problem "The MySQL build files are missing. As root on the VPS: apt install python3-dev default-libmysqlclient-dev build-essential pkg-config"

# Settings and data; readable for this user only
umask 077
mkdir -p "$shared/media" "$shared/private" "$shared/backups"
[ -s "$shared/secret_key" ] || "$python" -c 'import secrets; print(secrets.token_urlsafe(60))' > "$shared/secret_key"

own_env="$shared/.env"
[ -f "$own_env" ] || own_env="$project/.env"
[ -f "$own_env" ] || problem "The file $shared/.env is missing. It needs DB_NAME, DB_USER and DB_PASSWORD of the MySQL database."
for setting in DB_NAME DB_USER DB_PASSWORD; do grep -qE "^$setting=.+" "$own_env" || problem "$setting is missing in $own_env"; done
if grep -qiE '^DEBUG=["'"'"']?(true|1)' "$own_env"; then problem "DEBUG must be False in $own_env"; fi

old=$(readlink "$project/current" 2>/dev/null || true)
new="$project/releases/$release"
mkdir -p "$new"
tar -xzf "$archive" -C "$new"
# The lines of the own .env come last, so they count more
{ printf 'SECRET_KEY=%s\nALLOWED_HOSTS=%s\nDATA_DIR=%s\nWEBSITE_URL=%s\nCORS_ALLOWED_ORIGINS=%s\n' "$(cat "$shared/secret_key")" "$host" "$shared" "$website" "$website"; cat "$own_env"; } > "$new/.env"

cd "$new"
"$python" -m venv venv
venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt || problem "The Python packages could not be installed."
venv/bin/python manage.py collectstatic --noinput >/dev/null

venv/bin/python manage.py shell -v 0 -c "from django.db import connection; connection.ensure_connection()" > "$new/db.log" 2>&1 \
  || problem "MySQL does not work with these settings: $(tail -1 "$new/db.log")"
if [ -n "$old" ] && [ -x "$old/venv/bin/python" ]; then
  (cd "$old" && venv/bin/python manage.py dumpdata --natural-foreign -e contenttypes -e auth.permission -e sessions -o "$shared/backups/$release.json.gz") || problem "The backup of the database failed; nothing was changed."
  ls -1t "$shared"/backups/*.json.gz | tail -n +11 | xargs -r rm -f --
fi
venv/bin/python manage.py migrate --noinput || problem "The database could not be updated. The copy from before is in $shared/backups."
if [ -f "$shared/data.json" ]; then
  venv/bin/python manage.py load_first_data "$shared/data.json" || problem "The first data (shared/data.json) could not be loaded."
fi

if start "$new"; then
  ln -sfn "$new" "$project/current"
  pm2 save >/dev/null
  echo "The backend runs on port $port (version $release)."
else
  pm2 logs "$name" --lines 40 --nostream || true
  if [ -n "$old" ] && [ -d "$old" ]; then
    echo "Starting the version before it again."
    start "$old" && pm2 save >/dev/null
  else
    pm2 delete "$name" >/dev/null 2>&1 || true
  fi
  problem "The new version does not answer."
fi

ls -1dt "$project"/releases/*/ | tail -n +$((keep + 1)) | xargs -r rm -rf --
