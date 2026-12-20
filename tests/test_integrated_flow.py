from io import BytesIO
from uuid import uuid4

import numpy as np
from PIL import Image
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.environment.schemas import EnvironmentSnapshot, WeatherSnapshot, AQISnapshot
from backend.app.ports.vision import VisionAnalysis, VisionConfidence
from backend.app.ports.repositories import ReportCategory


def test_review_pdf_and_isolation(tmp_path, monkeypatch):
    async def environment(*args):
        return EnvironmentSnapshot(latitude=22.3, longitude=73.18,
                                   weather=WeatherSnapshot(), aqi=AQISnapshot())
    monkeypatch.setattr("backend.app.api.routes.incidents.fetch_environment", environment)
    class Vision:
        def analyze(self, image, content_type):
            assert image.startswith(b"\xff\xd8")
            return VisionAnalysis(ReportCategory.SMOKE, VisionConfidence.LOW, sources=("test stub",), simulated=True)
    app = create_app(tmp_path / "db", tmp_path / "storage", vision=Vision())
    owner = {"x-owner-id": "test-owner"}
    outsider = {"x-owner-id": "other-owner"}
    with TestClient(app) as client:
        missing = client.post("/api/v1/reports", headers=owner, json={"upload_id": str(uuid4())})
        assert missing.status_code == 404
        upload = client.post("/api/v1/uploads", headers=owner).json()["id"]
        image = BytesIO()
        Image.fromarray(np.random.default_rng(42).integers(80, 220, (480, 640, 3), dtype=np.uint8)).save(image, "JPEG")
        path = f"/api/v1/uploads/{upload}/content"
        assert client.put(path, headers=outsider, content=image.getvalue()).status_code == 404
        response = client.put(path, headers=owner, content=image.getvalue())
        assert response.status_code == 200, response.text
        assert client.get(f"/api/v1/uploads/{upload}/review", headers=outsider).status_code == 404
        assert client.get(f"/api/v1/uploads/{upload}/review", headers=owner).status_code == 200
        r = client.post("/api/v1/reports", headers=owner, json={"upload_id": upload, "latitude": 22.30123, "longitude": 73.18123, "privacy_approved": True})
        assert r.status_code == 202, r.text
        data = r.json()
        assert data["status"] == "review"
        assert data.get("analysis", {}).get("category") == "smoke"
        assert data["public_location"]["latitude"] == 22.3
        endpoint = f"/api/v1/reports/{data['id']}/analyze"
        assert client.post(endpoint, headers=owner, json={}).status_code == 400
        assert client.post(endpoint, headers=outsider, json={"privacy_approved":True}).status_code == 403
        analyzed = client.post(endpoint, headers=owner, json={"privacy_approved":True})
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["analysis"]["simulated"] is True
        incident = data["incident_id"]
        assert client.get("/api/v1/incidents", headers=owner).json()[0]["category"] == "smoke"
        pdf = client.post(f"/api/v1/incidents/{incident}/pdf", headers=owner)
        assert pdf.status_code == 200, pdf.text
        assert pdf.content.startswith(b"%PDF")
        export = "/api/v1/exports/" + pdf.headers["X-Export-ID"]
        assert client.get(export, headers=owner).content == pdf.content
        assert client.get(export, headers=outsider).status_code == 404
        assert client.delete(f"/api/v1/reports/{data['id']}", headers=owner).status_code == 204
        assert client.get("/api/v1/incidents", headers=owner).json() == []


def test_cognito_signed_token(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from jose import jwt
    from jose.utils import base64url_encode
    from datetime import datetime, timezone
    from backend.app.api import dependencies
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_numbers()
    def encode_int(value):
        return base64url_encode(value.to_bytes((value.bit_length()+7)//8, "big")).decode()
    issuer = "https://cognito-idp.us-east-1.amazonaws.com/test-pool"
    monkeypatch.setenv("COGNITO_ISSUER", issuer)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    monkeypatch.setattr(dependencies, "_jwks", lambda _: {"keys":[{"kty":"RSA","kid":"test", "n":encode_int(public.n), "e":encode_int(public.e)}]})
    claims = {"iss":issuer,"aud":"test-client","sub":"test-owner","token_use":"id","exp":int(datetime.now(timezone.utc).timestamp())+300}
    token = jwt.encode(claims,key,algorithm="RS256",headers={"kid":"test"})
    app = create_app(tmp_path / "jwt.db", tmp_path / "jwt-storage", auth_enabled=True)
    with TestClient(app) as client:
        assert client.get("/api/v1/incidents", headers={"Authorization":"Bearer "+token}).status_code == 200
        wrong = jwt.encode({**claims,"aud":"other-client"},key,algorithm="RS256",headers={"kid":"test"})
        assert client.get("/api/v1/incidents", headers={"Authorization":"Bearer "+wrong}).status_code == 401


def test_dynamo_serialization():
    from backend.app.adapters.aws import DynamoRepository
    from backend.app.ports.repositories import Report, ReportStatus, PublicLocation
    repository = DynamoRepository(None, "report")
    obj = Report(id="id", owner_id="owner", status=ReportStatus.REVIEW, public_location=PublicLocation(22.3,73.18))
    assert repository._decode(repository._item(obj)).to_dict() == obj.to_dict()
