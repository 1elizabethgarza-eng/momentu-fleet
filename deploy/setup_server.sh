#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server for Captain Momentum V2. Run as root.
# Layout: code in /opt/momentum-fleet/app, database + voice notes + backups in /var/lib/momentum-fleet/data,
# settings (.env, config.toml) in /etc/momentum-fleet (readable only by the bot's user).
set -euo pipefail

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y upgrade
DEBIAN_FRONTEND=noninteractive apt-get -y install python3 python3-venv sqlite3 unattended-upgrades
timedatectl set-timezone UTC

id momentum >/dev/null 2>&1 || useradd --system --home /var/lib/momentum-fleet --shell /usr/sbin/nologin momentum
install -d -o momentum -g momentum -m 750 /var/lib/momentum-fleet /var/lib/momentum-fleet/data
install -d -o root -g momentum -m 750 /etc/momentum-fleet
install -d -o root -g root -m 755 /opt/momentum-fleet

python3 -m venv /opt/momentum-fleet/venv
/opt/momentum-fleet/venv/bin/pip install --quiet --upgrade pip
/opt/momentum-fleet/venv/bin/pip install --quiet -r /opt/momentum-fleet/app/requirements.txt

install -m 644 /opt/momentum-fleet/app/deploy/momentum-fleet.service /etc/systemd/system/momentum-fleet.service
systemctl daemon-reload
systemctl enable momentum-fleet          # starts on every boot; started by hand the first time
echo "Setup done. Put .env and config.toml in /etc/momentum-fleet, the database in /var/lib/momentum-fleet/data,"
echo "then: systemctl start momentum-fleet && journalctl -u momentum-fleet -f"
