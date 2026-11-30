import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends,FastAPI,HTTPException,Request
from fastapi.responses import FileResponse,JSONResponse
from fastapi.security import HTTPAuthorizationCredentials,HTTPBearer

from . import VERSION
from .chemistry import normalize
from .contracts import JobRequest
from .jobs import Jobs
from .input_adapter import read_rows
from .settings import Settings


def parse_request(request):
    rows=read_rows(request)
    if not isinstance(rows,list) or not 1 <= len(rows) <= 25:
        raise ValueError('每批须包含1–25张谱图')
    measurements = [normalize(row,ms_level=request.ms_level,mass_convention=request.mass_convention,adduct=request.adduct) for row in rows]
    if len({m['spectrum_id'] for m in measurements}) != len(measurements):
        raise ValueError('同批次样品ID不能重复')
    if request.options.mode in ('full','agent') and any(m['adduct'] not in ('[M+H]+','[M-H]-') for m in measurements):
        raise ValueError('完整核验首版仅支持[M+H]+和[M-H]-；其他加合物可使用检索模式')
    return measurements


def create_app(settings=None,*,jobs_factory=Jobs):
    settings = settings or Settings.from_env()
    jobs = jobs_factory(settings)
    @asynccontextmanager
    async def lifespan(app):
        yield
        jobs.close()
    app = FastAPI(title='MS/MS 结构候选核验服务',version=VERSION,lifespan=lifespan)
    app.state.jobs = jobs
    security = HTTPBearer(auto_error=False)
    def authorize(credentials:HTTPAuthorizationCredentials|None=Depends(security)):
        if settings.api_token and (not credentials or not hmac.compare_digest(credentials.credentials,settings.api_token)):
            raise HTTPException(401,'需要有效的服务访问令牌',headers={'WWW-Authenticate':'Bearer'})

    @app.middleware('http')
    async def size_limit(request:Request,call_next):
        length = request.headers.get('content-length')
        if length and (not length.isdigit() or int(length)>2_500_000):
            return JSONResponse({'detail':'请求体过大'},status_code=413)
        return await call_next(request)

    @app.get('/health')
    def health():
        return dict(status='ok',version=VERSION,workers=1)

    @app.get('/ready',dependencies=[Depends(authorize)])
    def ready():
        capabilities = settings.capabilities()
        full_ready = all(capabilities.values())
        return dict(retrieval_ready=True,full_ready=full_ready,capabilities=capabilities)

    @app.get('/',dependencies=[Depends(authorize)],include_in_schema=False)
    def index():
        return FileResponse(Path(__file__).resolve().parents[1]/'web/static_dev/spectral-service.html')

    @app.get('/api/jobs',dependencies=[Depends(authorize)])
    def list_jobs():
        return dict(jobs=jobs.list())

    @app.post('/api/jobs',status_code=202,dependencies=[Depends(authorize)])
    def submit(request:JobRequest):
        try:
            measurements = parse_request(request)
            capabilities = settings.capabilities()
            if request.options.mode in ('full','agent') and not settings.auto_setup and not all(capabilities[k] for k in ('uv','sirius','extract_trees','metfrag','magma','vendor')):
                raise ValueError('完整计算工具尚未就绪；可先使用检索模式，或等待管理员完成安装')
            if request.options.mode in ('full','agent') and request.options.use_model and not capabilities['model']:
                raise ValueError('完整流程的模型分析未配置；请配置模型，或明确关闭模型分析')
            return jobs.submit(measurements,request.options)
        except (ValueError,TypeError,KeyError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.get('/api/jobs/{jid}',dependencies=[Depends(authorize)])
    def get_job(jid:str):
        try:
            return jobs.get(jid)
        except KeyError as exc:
            raise HTTPException(404,'任务不存在') from exc

    @app.post('/api/jobs/{jid}/cancel',dependencies=[Depends(authorize)])
    def cancel(jid:str):
        try:
            return jobs.cancel(jid)
        except KeyError as exc:
            raise HTTPException(404,'任务不存在') from exc

    @app.get('/api/jobs/{jid}/artifacts/{path:path}',dependencies=[Depends(authorize)])
    def artifact(jid:str,path:str):
        try:
            return FileResponse(jobs.artifact(jid,path))
        except (KeyError,FileNotFoundError) as exc:
            raise HTTPException(404,'文件不存在') from exc
    return app
