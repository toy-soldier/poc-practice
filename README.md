# POC practice

- Frontend: **Streamlit** app at `frontend/`
- Backend: **FastAPI** app at `backend/`
- Database: **Postgres**

Relies on `.env` to store secrets.  For **JWT_SECRET**,  you can generate it using:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
