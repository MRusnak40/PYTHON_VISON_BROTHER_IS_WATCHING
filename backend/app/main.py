from fastapi import FastAPI
from .coding_tasks import router as coding_tasks_router, usage_router

app = FastAPI(
    title="Vision Detector Api",
    version="0.1.0"
)
app.include_router(coding_tasks_router)
app.include_router(usage_router)

@app.get("/")
def root():
    return{
        "nessage":"Vision detector is running"
    }
    
    
    
    
    
@app.get("/health")
def health():
    return{
        "status":"ok"
    }



