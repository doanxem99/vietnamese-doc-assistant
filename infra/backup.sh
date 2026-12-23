#!/bin/sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
INTERVAL_SECONDS="${BACKUP_INTERVAL_SECONDS:-86400}"

mkdir -p "$BACKUP_DIR"

run_backup() {
	timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
	temp_file="$BACKUP_DIR/${PGDATABASE}_${timestamp}.dump.tmp"
	final_file="$BACKUP_DIR/${PGDATABASE}_${timestamp}.dump"
	if ! pg_dump --format=custom --no-owner --no-privileges --file="$temp_file"; then
		rm -f "$temp_file"
		echo "backup failed: $PGDATABASE" >&2
		return 1
	fi
	mv "$temp_file" "$final_file"
	find "$BACKUP_DIR" -maxdepth 1 -type f -name "${PGDATABASE}_*.dump" \
		-mtime +"$RETENTION_DAYS" -delete 2>/dev/null || true
	echo "backup: $final_file"
}

case "${1:-daemon}" in
	once)
		run_backup
		;;
	daemon)
		if [ "$INTERVAL_SECONDS" -le 0 ]; then
			echo "BACKUP_INTERVAL_SECONDS must be positive" >&2
			exit 2
		fi
		while true; do
			if ! run_backup; then
				echo "backup cycle failed; retrying after ${INTERVAL_SECONDS}s" >&2
			fi
			sleep "$INTERVAL_SECONDS"
		done
		;;
	*)
		echo "usage: vda-backup [daemon|once]" >&2
		exit 2
		;;
esac
