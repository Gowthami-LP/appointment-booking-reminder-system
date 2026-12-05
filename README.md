# Appointment Booking & Reminder System

A beginner-friendly backend project using Python, FastAPI, MongoDB, Redis, Celery and Celery Beat.

## Features
- JWT registration/login and role-based access (`admin`, `doctor`, `patient`)
- Doctor CRUD and weekly availability
- Appointment booking, listing, cancellation and rescheduling
- MongoDB persistence and unique slot protection
- Redis caching for doctor lists
- Celery background booking emails and periodic appointment reminders
- Task status endpoint
- Appointment CSV report generation
- Logging, exception handling, Pytest, Ruff, Bandit, pip-audit, Gitleaks and Trivy workflow
- Docker Compose for API, MongoDB, Redis, worker and Beat

> This is an educational starter project, not a production-ready clinical system. Before production, add stronger operational controls, audit trails, privacy/compliance review, rate limiting, email provider integration, backup/restore, monitoring and security hardening.

## Quick start (Docker)
1. Copy `.env.example` to `.env`.
2. Change `JWT_SECRET_KEY` and SMTP values.
3. Run:
   ```bash
   docker compose up --build
   ```
4. Open Swagger: http://localhost:8000/docs
5. Health check: http://localhost:8000/health

The API, worker and Beat share the same image and environment. MongoDB data persists in a named Docker volume.
If port 8000 is already in use, set `$env:API_PORT = "8012"` in PowerShell (or `API_PORT` in `.env`) before starting Compose, then use http://localhost:8012/docs. Similarly, `MONGODB_PORT` and `REDIS_PORT` can be overridden if ports `27017` or `6379` are busy on the host.
Local CORS access is enabled for common localhost frontend ports. For another frontend origin, add its exact origin (scheme, hostname and port, with no path) to the comma-separated `CORS_ORIGINS` value in `.env`, then restart the API. Do not use `*` for production origins.

## Local development (Windows / PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
docker run -d --name appointment-mongodb -p 27017:27017 -v appointment_mongo_data:/data/db mongo:8
docker run -d --name appointment-redis -p 6379:6379 redis:7
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:REDIS_URL = "redis://localhost:6379/0"
$env:CELERY_BROKER_URL = "redis://localhost:6379/0"
$env:CELERY_RESULT_BACKEND = "redis://localhost:6379/1"
uvicorn app.main:app --reload
```
Run Celery worker in WSL/Linux (Celery's default prefork pool is not officially supported on Windows):
```bash
celery -A app.tasks.celery_app:celery_app worker --loglevel=info
celery -A app.tasks.celery_app:celery_app beat --loglevel=info
```

## First-time setup
Register a user through `POST /api/v1/auth/register`. Public registration allows `patient` and `doctor` roles only. For local learning, promote a trusted account to `admin` manually in MongoDB after registration (update that user's `role` field). Never allow public self-registration as admin.

For local Docker development, after registering the trusted account, promote it from PowerShell with:
```powershell
$query = "db.users.updateOne({email: 'YOUR_REGISTERED_EMAIL'}, {`$set: {role: 'admin'}})"
docker compose exec mongodb mongosh --quiet appointment_db --eval $query
```
Replace `YOUR_REGISTERED_EMAIL` with the account email, then sign in again to get a token with the updated role.

### Example registration
```json
{
  "name": "Rahul Kumar",
  "email": "rahul@example.com",
  "password": "StrongPass123!",
  "phone": "9876543210",
  "role": "patient"
}
```

### Example login
```json
{
  "email": "rahul@example.com",
  "password": "StrongPass123!"
}
```
For Swagger's **Authorize** button, enter your email in the `username` field and your password. The button uses `POST /api/v1/auth/token`. The JSON login endpoint `POST /api/v1/auth/login` is also available for clients that prefer a JSON request body. After login, Swagger adds the bearer token automatically.

### Create doctor (admin only)
```json
{
  "name": "Dr. Priya",
  "specialization": "Cardiology",
  "email": "priya@clinic.example",
  "phone": "9876543211",
  "consultation_fee": 500
}
```

### Add availability (doctor or admin)
```json
{
  "doctor_id": "DOCTOR_ID",
  "weekday": 0,
  "start_time": "09:00",
  "end_time": "17:00",
  "slot_duration_minutes": 30
}
```
`weekday`: Monday=0 through Sunday=6. Availability is a weekly rule. The sample implementation returns slots for a requested date and checks existing bookings.

### Book appointment
```json
{
  "doctor_id": "DOCTOR_ID",
  "appointment_date": "2026-12-10",
  "start_time": "10:00",
  "reason": "Regular checkup"
}
```
All appointment timestamps are interpreted in `APP_TIMEZONE` and stored as UTC. The project uses a unique `(doctor_id, start_at)` index as a final double-booking guard.

## API overview
- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/token`, `GET /api/v1/auth/me`
- `POST /api/v1/doctors`, `GET /api/v1/doctors`, `GET /api/v1/doctors/{doctor_id}`, `PATCH /api/v1/doctors/{doctor_id}`, `DELETE /api/v1/doctors/{doctor_id}`
- `POST /api/v1/availability`, `GET /api/v1/availability/{doctor_id}`, `GET /api/v1/availability/{doctor_id}/slots?date=YYYY-MM-DD`
- `POST /api/v1/appointments`, `GET /api/v1/appointments`, `GET /api/v1/appointments/{appointment_id}`, `PATCH /api/v1/appointments/{appointment_id}/cancel`, `PATCH /api/v1/appointments/{appointment_id}/reschedule`
- `GET /api/v1/notifications`, `GET /api/v1/tasks/{task_id}`, `POST /api/v1/reports/appointments`, `GET /api/v1/reports/appointments/{filename}`
- `GET /health`, `GET /health/ready`

## Important implementation notes
- The demo reminder dispatcher runs every minute and looks for pending reminders due in the next minute.
- Booking creates 24-hour and 1-hour reminder documents. The dispatcher marks reminders as `PROCESSING` before enqueueing to reduce duplicate sends.
- For production, use an outbox pattern or transactional workflow for reliable booking + task dispatch, and implement stronger idempotency/locking for reminder delivery.
- SMTP settings are optional. If not configured, email tasks log the message rather than sending it.
- CSV report generation is a Celery task; task status/result is available through `/api/v1/tasks/{task_id}`.
