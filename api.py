import os
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()

from src.intent_parser.parser        import parse_intent
from src.figma_classifier.classifier import classify_tag, classify_figma_file
from src.code_generator.generator    import generate_project
from src.self_healer.healer          import heal_project
from src.advisor.advisor             import advise

app = FastAPI(
    title       = "LaunchPad AI - ML Service",
    description = "The ML brain of LaunchPad AI.",
    version     = "1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)

class IntentRequest(BaseModel):
    description: str

class TagRequest(BaseModel):
    tag: str

class TagsRequest(BaseModel):
    tags: List[str]

class GenerateRequest(BaseModel):
    description: str
    tags: Optional[List[str]] = []

class HealRequest(BaseModel):
    project_dir: str

class AdviseRequest(BaseModel):
    description: str


@app.get("/")
def root():
    return {"service": "LaunchPad AI - ML Service", "version": "1.0.0", "status": "running"}

@app.get("/health")
def health():
    return {
        "status": "healthy", "service": "LaunchPad ML",
        "modules": {
            "intent_parser": "online", "figma_classifier": "online",
            "code_generator": "online", "self_healer": "online",
            "business_advisor": "online",
        }
    }

@app.post("/parse-intent")
def parse_intent_endpoint(request: IntentRequest):
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="Description cannot be empty")
    try:
        return {"success": True, "manifest": parse_intent(request.description)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/classify-tag")
def classify_tag_endpoint(request: TagRequest):
    if not request.tag.strip():
        raise HTTPException(status_code=400, detail="Tag cannot be empty")
    try:
        return {"success": True, "result": classify_tag(request.tag)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/classify-tags")
def classify_tags_endpoint(request: TagsRequest):
    if not request.tags:
        raise HTTPException(status_code=400, detail="Tags list cannot be empty")
    try:
        return {"success": True, "result": classify_figma_file(request.tags)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate-project")
def generate_project_endpoint(request: GenerateRequest):
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="Description cannot be empty")
    try:
        manifest    = parse_intent(request.description)
        tag_results = []
        if request.tags:
            tag_results = classify_figma_file(request.tags).get("components", [])
        summary = generate_project(manifest, tag_results)
        return {"success": True, "manifest": manifest, "summary": summary}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/heal-project")
def heal_project_endpoint(request: HealRequest):
    if not request.project_dir.strip():
        raise HTTPException(status_code=400, detail="project_dir cannot be empty")
    if not os.path.exists(request.project_dir):
        raise HTTPException(status_code=404, detail=f"Not found: {request.project_dir}")
    try:
        return {"success": True, "report": heal_project(request.project_dir)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/advise-business")
def advise_business_endpoint(request: AdviseRequest):
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="Description cannot be empty")
    try:
        manifest = parse_intent(request.description)
        return {"success": True, "manifest": manifest, "advice": advise(manifest)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
