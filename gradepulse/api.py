import os
import secrets
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse
from .store import Store


def create_app(store=None, password=None):
    store = store or Store(Path(os.getenv('GRADEPULSE_DB', 'data/grades.db')))
    password = password if password is not None else os.getenv('GRADEPULSE_PASSWORD', '')
    security = HTTPBasic(auto_error=False)

    def auth(credentials: HTTPBasicCredentials | None = Depends(security)):
        if not password:
            raise HTTPException(503, 'Set GRADEPULSE_PASSWORD before using the API')
        if credentials is None or not secrets.compare_digest(credentials.username.encode(), b'gradepulse') or not secrets.compare_digest(credentials.password.encode(), password.encode()):
            raise HTTPException(401, 'Authentication required', headers={'WWW-Authenticate': 'Basic'})

    app = FastAPI(title='GradePulse', version='0.1.0', docs_url=None, redoc_url=None, openapi_url=None)

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    @app.get('/api/grades', dependencies=[Depends(auth)])
    def grades():
        return store.grades()

    @app.get('/api/events', dependencies=[Depends(auth)])
    def events(limit: int = Query(100, ge=1, le=500)):
        return store.events(limit)

    @app.get('/api/status', dependencies=[Depends(auth)])
    def status():
        return store.status()

    @app.get('/', response_class=HTMLResponse, dependencies=[Depends(auth)])
    def dashboard():
        return Path(__file__).with_name('dashboard.html').read_text(encoding='utf-8')

    @app.middleware('http')
    async def no_cache(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response
    return app
