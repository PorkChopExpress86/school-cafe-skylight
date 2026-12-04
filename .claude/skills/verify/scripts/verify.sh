#!/usr/bin/env bash
# Launch, check, and tear down an isolated verification instance of the
# school lunch planner. Never touches the production `app` service, its
# image tag, its data/app.db, or the Skylight account.
#
# Usage: verify.sh launch | doctor | evidence <name> | snapshot <dir> <date>
#                  | pick-week [from-date] | cleanup
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
NAME="scs-verify"
IMAGE="school-cafe-skylight:verify"
PORT="${VERIFY_PORT:-8015}"
BASE="http://127.0.0.1:${PORT}"
STATE_DIR="${VERIFY_STATE_DIR:-$HOME/.cache/school-cafe-verify}"
DATA_DIR="$STATE_DIR/data"
EVIDENCE_ROOT="${VERIFY_EVIDENCE_DIR:-$REPO_ROOT/.verify-evidence}"

die() { echo "verify: $*" >&2; exit 1; }

# The paths backend/Containerfile copies into the image. Hashing their
# working-tree contents (tracked and untracked, minus ignored files) lets
# doctor tell when the running image no longer matches the code on disk.
BUILD_INPUTS=(backend/Containerfile backend/requirements.txt backend/lunch_planner backend/tools frontend)

source_hash() {
	(
		cd "$REPO_ROOT"
		git ls-files -z -co --exclude-standard -- "${BUILD_INPUTS[@]}" \
			| sort -zu \
			| while IFS= read -r -d '' f; do [[ -f $f ]] && printf '%s\0' "$f"; done \
			| xargs -0 sha256sum \
			| sha256sum | cut -c1-16
	)
}

school_env_file() {
	# Only SchoolCafe settings reach the container. Skylight variables are
	# forced empty so Meal-plan Publication cannot write to a real calendar.
	local out="$STATE_DIR/verify.env"
	mkdir -p "$STATE_DIR"
	if [[ -f "$REPO_ROOT/.env" ]]; then
		# Compose strips surrounding quotes from .env values; `docker run
		# --env-file` does not, so strip one matching pair here.
		grep -E '^(SCHOOL_ID|SCHOOL_SERVING_LINE|SCHOOL_MEAL_TYPE|SCHOOL_GRADE|SCHOOL_CAFE_BREAKFAST_SERVING_LINE)=' "$REPO_ROOT/.env" \
			| sed -E "s/^([A-Z_]+)=([\"'])(.*)\\2[[:space:]]*\$/\\1=\\3/" > "$out" || true
	else
		: > "$out"
	fi
	printf 'SKYLIGHT_EMAIL=\nSKYLIGHT_PASSWORD=\nSKYLIGHT_FRAME_ID=\nDATABASE_PATH=/data/app.db\n' >> "$out"
	echo "$out"
}

launch() {
	if docker container inspect "$NAME" >/dev/null 2>&1; then
		die "container $NAME already exists; run '$0 doctor' or '$0 cleanup' first"
	fi
	if ss -ltn "sport = :$PORT" | grep -q LISTEN; then
		die "port $PORT is already in use by something this script did not start"
	fi
	docker build -q -f "$REPO_ROOT/backend/Containerfile" \
		--build-arg UID="$(id -u)" --build-arg GID="$(id -g)" \
		--label scs-verify.source="$(source_hash)" \
		-t "$IMAGE" "$REPO_ROOT" >/dev/null
	mkdir -p "$DATA_DIR"
	docker run -d --name "$NAME" --label scs-verify=1 \
		--env-file "$(school_env_file)" \
		-v "$DATA_DIR:/data" \
		-p "127.0.0.1:$PORT:8000" \
		"$IMAGE" >/dev/null
	for _ in $(seq 1 30); do
		if curl -fsS "$BASE/api/health" 2>/dev/null | grep -q '"ok"' \
			&& curl -fsS "$BASE/api/week" 2>/dev/null | grep -q '"kids"'; then
			echo "ready: $BASE (data: $DATA_DIR)"
			return 0
		fi
		sleep 1
	done
	docker logs --tail 40 "$NAME" >&2 || true
	die "instance did not become ready within 30s"
}

doctor() {
	local ok=1
	check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1"; ok=0; fi; }
	echo "doctor: $NAME on $BASE"
	check "container is running" \
		"[[ \$(docker inspect -f '{{.State.Running}}' $NAME 2>/dev/null) == true ]]"
	check "container carries the scs-verify label (we started it)" \
		"[[ \$(docker inspect -f '{{index .Config.Labels \"scs-verify\"}}' $NAME 2>/dev/null) == 1 ]]"
	check "container runs the current :verify image" \
		"[[ \$(docker inspect -f '{{.Image}}' $NAME 2>/dev/null) == \$(docker image inspect -f '{{.Id}}' $IMAGE 2>/dev/null) ]]"
	check "image was built from the code on disk (relaunch if this fails)" \
		"[[ \$(docker image inspect -f '{{index .Config.Labels \"scs-verify.source\"}}' $IMAGE 2>/dev/null) == \$(source_hash) ]]"
	check "Skylight credentials are empty inside the container" \
		"! docker exec $NAME sh -c 'test -n \"\$SKYLIGHT_EMAIL\$SKYLIGHT_PASSWORD\"'"
	check "DATABASE_PATH is the scratch /data/app.db" \
		"[[ \$(docker exec $NAME printenv DATABASE_PATH 2>/dev/null) == /data/app.db ]]"
	check "/api/health answers ok" "curl -fsS $BASE/api/health 2>/dev/null | grep -q '\"ok\"'"
	check "/api/week returns seeded kids" "curl -fsS $BASE/api/week 2>/dev/null | grep -q '\"kids\"'"
	[[ $ok == 1 ]] || { echo "doctor: instance is NOT safe to drive"; return 1; }
	echo "doctor: instance is safe to drive"
}

evidence() {
	local dir="$EVIDENCE_ROOT/$(date +%Y%m%d-%H%M%S)-${1:?usage: evidence <name>}"
	mkdir -p "$dir"
	echo "$dir"
}

snapshot() {
	local dir="${1:?usage: snapshot <evidence-dir> <YYYY-MM-DD>}" day="${2:?usage: snapshot <evidence-dir> <YYYY-MM-DD>}"
	[[ -d $dir ]] || die "evidence dir $dir does not exist; create it with '$0 evidence <name>'"
	curl -fsS "$BASE/api/week?date=$day" > "$dir/api-week.json"
	curl -fsS "$BASE/api/month?month=${day:0:7}" > "$dir/api-month.json"
	docker exec "$NAME" python -c '
import json, sqlite3, sys
c = sqlite3.connect("/data/app.db"); c.row_factory = sqlite3.Row
queries = {
    "kids": "SELECT * FROM kids ORDER BY id",
    "selections": "SELECT * FROM selections ORDER BY menu_date, kid_id",
    "selection_history": "SELECT * FROM selection_history ORDER BY id",
    "menu_item_overrides": "SELECT * FROM menu_item_overrides",
    "menu_sync_log": "SELECT * FROM menu_sync_log ORDER BY id DESC LIMIT 5",
}
json.dump({k: [dict(r) for r in c.execute(q)] for k, q in queries.items()}, sys.stdout, indent=2)
' > "$dir/db.json"
	echo "saved api-week.json, api-month.json, db.json to $dir"
}

pick_week() {
	# Print the first Monday, from the given date onward, whose week has
	# published SchoolCafe entrees. Weekends start at the coming Monday,
	# matching the Menu Catalog Refresh window.
	local day="${1:-$(date +%F)}" dow monday
	dow=$(date -d "$day" +%u)
	if (( dow >= 6 )); then monday=$(date -d "$day +$((8 - dow)) days" +%F)
	else monday=$(date -d "$day -$((dow - 1)) days" +%F); fi
	for _ in $(seq 1 8); do
		if curl -fsS "$BASE/api/week?date=$monday" 2>/dev/null \
			| python3 -c 'import json,sys; sys.exit(0 if any(d["entrees"] for d in json.load(sys.stdin)["week"]) else 1)'; then
			echo "$monday"
			return 0
		fi
		monday=$(date -d "$monday +7 days" +%F)
	done
	die "no published SchoolCafe week in the 8 weeks from $day"
}

cleanup() {
	if docker container inspect "$NAME" >/dev/null 2>&1; then
		[[ $(docker inspect -f '{{index .Config.Labels "scs-verify"}}' "$NAME") == 1 ]] \
			|| die "container $NAME lacks the scs-verify label; refusing to remove it"
		docker rm -f "$NAME" >/dev/null
		echo "removed container $NAME"
	fi
	rm -rf "$DATA_DIR" "$STATE_DIR/verify.env"
	echo "removed scratch data; evidence kept in $EVIDENCE_ROOT"
}

case "${1:-}" in
	launch) launch ;;
	doctor) doctor ;;
	evidence) evidence "${2:-}" ;;
	snapshot) snapshot "${2:-}" "${3:-}" ;;
	pick-week) pick_week "${2:-}" ;;
	cleanup) cleanup ;;
	*) die "usage: $0 launch | doctor | evidence <name> | snapshot <dir> <date> | pick-week [from-date] | cleanup" ;;
esac
