# Running Campus AI with Docker Desktop (Apple Silicon)

Three containers, same architecture as before — Docker only packages it:

| Container | What runs inside | Port on your Mac |
|---|---|---|
| `frontend` | React app (built with Vite, served by nginx) | http://127.0.0.1:5175 |
| `backend` | FastAPI with **all** existing services (one process, not microservices) | http://127.0.0.1:8001 |
| `db` | MySQL 8.4, database `campus_ai` (internal port 3306) | 127.0.0.1:**3307** (for Workbench) |

The camera stays in your browser; nothing needs USB access inside Docker. Data lives outside the images: the database in the `mysql-data` volume, and your photos, weights, outputs and DeepFace models are mounted from the project folder and `~/.deepface`.

> Docker on a Mac cannot use the Apple GPU. Face verification and YOLO run on the CPU inside the container, so they are slower than running directly on the Mac. Train X3D on the Mac (not in Docker).

## 1. One-time setup

1. Install **Docker Desktop for Mac (Apple Silicon)** and start it. In *Settings → Resources* give it at least **6 GB memory** (TensorFlow + PyTorch need it).
2. Stop the non-Docker servers so ports 8001 and 5175 are free (your Mac's MySQL can keep running; Docker uses 3307):
   ```sh
   kill $(lsof -t -iTCP:8001 -sTCP:LISTEN) $(lsof -t -iTCP:5175 -sTCP:LISTEN) 2>/dev/null
   ```
3. In the project folder, create `.env` from the example and set passwords:
   ```sh
   cd ~/Downloads/CampusAI
   cp .env.example .env
   open -e .env
   ```
   Set `CAMPUS_DB_PASSWORD` and `MYSQL_ROOT_PASSWORD` (any strong values: this is a new MySQL server inside Docker). Website logins do not change — they come from the imported `users` table.
4. Make a **fresh** backup of your current database and put it where the MySQL container imports it on its first start:
   ```sh
   mysqldump -u campus -p --no-tablespaces --single-transaction campus_ai > ~/campus_ai-backup.sql
   cp ~/campus_ai-backup.sql docker/mysql-init/01-campus_ai.sql
   ```
5. Check the files the backend mounts:
   ```sh
   ls datasets/students/images/        # hussien.jpg jaida.jpg mariam.jpg zeina.jpg
   ls ~/.deepface/weights/             # retinaface.h5 arcface_weights.h5
   [ -f yolov8n.pt ] && mv yolov8n.pt weights/   # keep YOLO weights in weights/ so they are not downloaded again
   ```

## 2. Start and stop

```sh
docker compose up --build        # first build downloads ~600 MB (TensorFlow, PyTorch); later starts are fast and need no internet
```

First start also imports your backup (1–2 min). When the logs settle, open **http://127.0.0.1:5175** and log in with your usual accounts. In another terminal:

```sh
docker compose ps                 # db and backend should show "healthy"
curl -s http://127.0.0.1:8001/health
```

```sh
docker compose down               # stop (data is kept)
docker compose up                 # start again (add --build only after code changes)
docker compose restart backend    # e.g. after new X3D weights were trained into weights/
docker compose logs -f backend    # backend output and errors
```

**Never run `docker compose down -v`** unless you really want to delete the Docker copy of the database (`-v` removes the volume). Your Mac's own MySQL is never touched by Docker.

## 3. Check the migrated data

Run the same query against your Mac's MySQL (port 3306) and the Docker MySQL (port 3307); the numbers should match (audit logs grow as soon as you log in to the Docker version):

```sh
Q="SELECT (SELECT COUNT(*) FROM users) users, (SELECT COUNT(*) FROM camera_recordings) recordings,
 (SELECT COUNT(*) FROM camera_recording_chunks) chunks, (SELECT COUNT(*) FROM camera_detections) detections,
 (SELECT COUNT(*) FROM face_verification_results) verifications, (SELECT COUNT(*) FROM alerts) alerts,
 (SELECT COUNT(*) FROM audit_logs) audit_logs;"
mysql -u campus -p -h 127.0.0.1 -P 3306 campus_ai -e "$Q"    # Mac MySQL
mysql -u campus -p -h 127.0.0.1 -P 3307 campus_ai -e "$Q"    # Docker MySQL (password from .env)
```

MySQL Workbench: add a connection to `127.0.0.1`, port `3307`, user `campus` for the Docker database (port `3306` is still your Mac's database).

## 4. Troubleshooting

| Problem | Fix |
|---|---|
| `port is already allocated` (8001 / 5175) | A non-Docker server is still running: step 1.2. |
| `required variable CAMPUS_DB_PASSWORD is missing` | `.env` is missing or empty: step 1.3. |
| Backend `unhealthy` / restarting | `docker compose logs backend`. "Set CAMPUS_ADMIN_PASSWORD" means no backup was imported: put the `.sql` in `docker/mysql-init/` before the first start, or set `CAMPUS_ADMIN_PASSWORD` in `.env`. |
| Backup was not imported | It is only imported into an **empty** volume. Check `docker compose logs db`. Re-importing requires deleting the volume (`docker volume rm campus-ai_mysql-data`), which erases the Docker copy — do it only on purpose. |
| Face verification says models are loading for a long time | First load on CPU can take ~1 min; check `docker compose logs backend`. If it downloads weights, `~/.deepface/weights` was not found. |
| Build fails with `Connection timed out` / `Could not resolve` | The internet connection dropped or is too slow. Run `docker compose build backend` again: finished steps and finished downloads are kept, so it continues where it stopped. The backend needs about 600 MB of downloads once; a faster connection (e.g. university Wi-Fi) helps a lot. |
| Build fails at the PyTorch step | Docker needs internet access to download.pytorch.org; retry `docker compose build backend`. |
| Everything is slow | Expected on CPU; give Docker more CPUs/memory in Docker Desktop settings. |
