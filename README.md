# VyaparTrack

Multi-Store Apparel Inventory, Logistics, GST POS & Customer Storefront Platform.

## Structure
- `frontend/`: HTML5, CSS3, Vanilla JS, and product image assets (Admin Portal, Cashier POS, Customer Storefront)
- `backend/`: FastAPI backend application (`main.py`, `core/`, `schemas/`, `services/`, `routers/`)
- `database/`: SQLAlchemy engine & migrations (`sqlalchemy_engine.py`), ORM models (`models.py`), data repositories (`repositories/`), initial seed (`seed.py`), and `vypartrack.db`
- `tests/`: Automated `pytest` unit and integration suite

## Setup & Run Server
Install dependencies:
```powershell
pip install -r requirements.txt
```

From inside `vypartrack/`:
```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

From the parent workspace folder (`dashboard/`):
```powershell
python -m uvicorn backend.main:app --app-dir vypartrack --reload --port 8000
```

## Portal URLs
- Admin Dashboard: `http://127.0.0.1:8000/admin` (or `/`)
- Cashier POS: `http://127.0.0.1:8000/pos`
- Customer Storefront: `http://127.0.0.1:8000/storefront`
- Sign In / Sign Up: `http://127.0.0.1:8000/login`
- API Docs: `http://127.0.0.1:8000/docs`

## Run Tests
From inside `vypartrack/`:
```powershell
python -m pytest tests -v
```
