#!/bin/sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
DATA_DIR="${BACKUP_DATA_DIR:-/data}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
INTERVAL_SECONDS="${BACKUP_INTERVAL_SECONDS:-86400}"

mkdir -p "$BACKUP_DIR"

create_data_archive() {
	archive="$1"
	if [ ! -d "$DATA_DIR" ]; then
		echo "backup failed: data directory $DATA_DIR is missing" >&2
		return 1
	fi
	if [ -d "$DATA_DIR/uploads" ] && [ -d "$DATA_DIR/artifacts" ]; then
		tar -czf "$archive" -C "$DATA_DIR" uploads artifacts
	elif [ -d "$DATA_DIR/uploads" ]; then
		tar -czf "$archive" -C "$DATA_DIR" uploads
	elif [ -d "$DATA_DIR/artifacts" ]; then
		tar -czf "$archive" -C "$DATA_DIR" artifacts
	else
		tar -czf "$archive" -C "$DATA_DIR" .
	fi
}

run_backup() {
	timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
	temp_dump="$BACKUP_DIR/${PGDATABASE}_${timestamp}.dump.tmp"
	final_dump="$BACKUP_DIR/${PGDATABASE}_${timestamp}.dump"
	temp_archive="$BACKUP_DIR/${PGDATABASE}_${timestamp}_data.tar.gz.tmp"
	final_archive="$BACKUP_DIR/${PGDATABASE}_${timestamp}_data.tar.gz"
	if ! pg_dump --format=custom --no-owner --no-privileges --file="$temp_dump"; then
		rm -f "$temp_dump"
		echo "backup failed: $PGDATABASE" >&2
		return 1
	fi
	if ! create_data_archive "$temp_archive"; then
		rm -f "$temp_dump" "$temp_archive"
		return 1
	fi
	mv "$temp_dump" "$final_dump"
	mv "$temp_archive" "$final_archive"
	find "$BACKUP_DIR" -maxdepth 1 -type f \( -name "${PGDATABASE}_*.dump" -o -name "${PGDATABASE}_*_data.tar.gz" \) \
		-mtime +"$RETENTION_DAYS" -delete 2>/dev/null || true
	echo "backup: $final_dump $final_archive"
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
