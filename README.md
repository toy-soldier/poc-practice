# POC practice

- Frontend: **Streamlit** app at `frontend/`
- Backend: **FastAPI** app at `backend/`
- Database: **Postgres**

Relies on `.env` to store secrets.  For **JWT_SECRET**,  you can generate it using:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

This application also has a Docker Compose file.  To run the whole application stack, run 

```bash
docker compose up -d
```

To access pgAdmin, you can go to http://localhost:5050.


To shut down the application stack, use 

```bash
docker compose down
```

To also delete the volume associated with the application database, add `-v` at the end. 