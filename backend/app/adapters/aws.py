"""Cloud persistence; private objects and owner-scoped records."""
import hashlib
import json
from datetime import datetime

from ..ports.repositories import (
    Report, Incident, ReportStatus, ReportCategory, PrivacyStatus, PublicLocation,
    NotFoundError, ForbiddenError, utc_now,
)
from ..ports.storage import StoredObject


class S3Adapter:
    def __init__(self, bucket, client):
        self.bucket, self.client = bucket, client

    def _key(self, owner, key):
        if not key or any(p in ("", ".", "..") for p in key.split("/")) or "\\" in key:
            raise ValueError("Invalid object key")
        return "owners/" + hashlib.sha256(owner.encode()).hexdigest() + "/" + key

    def put(self, owner_id, key, content, content_type):
        self.client.put_object(Bucket=self.bucket, Key=self._key(owner_id, key),
                               Body=content, ContentType=content_type, ServerSideEncryption="AES256")
        return StoredObject(owner_id, key, content_type, len(content), utc_now())

    def _read(self, operation, owner, key):
        from botocore.exceptions import ClientError
        try:
            return operation(Bucket=self.bucket, Key=self._key(owner, key))
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                raise FileNotFoundError(key) from exc
            raise

    def get(self, owner_id, key):
        return self._read(self.client.get_object, owner_id, key)["Body"].read()

    def metadata(self, owner_id, key):
        data = self._read(self.client.head_object, owner_id, key)
        return StoredObject(owner_id, key, data["ContentType"], data["ContentLength"], data["LastModified"])

    def exists(self, owner_id, key):
        try:
            self.metadata(owner_id, key)
            return True
        except FileNotFoundError:
            return False

    def delete(self, owner_id, key):
        self.client.delete_object(Bucket=self.bucket, Key=self._key(owner_id, key))


class DynamoRepository:
    """Use the existing table partition keys and a JSON payload; no float coercion."""
    def __init__(self, table, kind):
        self.table, self.kind = table, kind
        self.key = kind + "_id"

    def close(self):
        pass

    def _decode(self, item):
        data = json.loads(item["payload"])
        data.pop("is_seeded", None)
        for name in ("created_at", "updated_at", "observed_at", "submitted_at"):
            if name in data:
                data[name] = datetime.fromisoformat(data[name])
        if data.get("public_location"):
            data["public_location"] = PublicLocation(**data["public_location"])
        if self.kind == "report":
            data["status"] = ReportStatus(data["status"])
            data["category"] = ReportCategory(data["category"]) if data["category"] else None
            data["privacy_status"] = PrivacyStatus(data["privacy_status"])
            return Report(**data)
        return Incident(**data)

    def _item(self, obj):
        return {self.key: obj.id, "owner_id": obj.owner_id, "payload": json.dumps(obj.to_dict())}

    def create(self, obj):
        self.table.put_item(Item=self._item(obj), ConditionExpression="attribute_not_exists(#id)",
                            ExpressionAttributeNames={"#id": self.key})
        return obj

    def seed(self, obj):
        obj.seeded = True
        return self.create(obj)

    def get(self, id, owner_id):
        item = self.table.get_item(Key={self.key: id}, ConsistentRead=True).get("Item")
        if not item:
            raise NotFoundError("Record not found")
        if item["owner_id"] != owner_id:
            raise ForbiddenError("Record belongs to another owner")
        return self._decode(item)

    def list_for_owner(self, owner_id):
        from boto3.dynamodb.conditions import Attr
        args = {"FilterExpression": Attr("owner_id").eq(owner_id)}
        result = []
        while True:
            page = self.table.scan(**args)
            result.extend(self._decode(x) for x in page.get("Items", []))
            if not page.get("LastEvaluatedKey"):
                return result
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def update(self, obj, owner_id):
        self.get(obj.id, owner_id)
        if obj.owner_id != owner_id:
            raise ForbiddenError("Owner mismatch")
        self.table.put_item(Item=self._item(obj), ConditionExpression="owner_id = :owner",
                            ExpressionAttributeValues={":owner": owner_id})
        return obj

    def delete(self, id, owner_id):
        self.get(id, owner_id)
        self.table.delete_item(Key={self.key: id}, ConditionExpression="owner_id = :owner",
                               ExpressionAttributeValues={":owner": owner_id})


class CloudDuplicateDetector:
    """Owner-scoped, DynamoDB-persistent duplicate index."""

    def __init__(self, table, perceptual_max_distance=8):
        self.table = table
        self.perceptual_max_distance = perceptual_max_distance

    @staticmethod
    def _phash(image_bytes):
        from imagehash import phash
        from PIL import Image, ImageOps
        from io import BytesIO
        with Image.open(BytesIO(image_bytes)) as image:
            image.load()
            normalized = ImageOps.exif_transpose(image).convert("RGB")
        return str(phash(normalized, hash_size=8))

    @staticmethod
    def _hamming(left, right):
        if len(left) != len(right):
            return 999
        return sum(a != b for a, b in zip(f"{int(left, 16):0160b}", f"{int(right, 16):0160b}"))

    def detect(self, owner_id=None, observation_id=None, report_id=None, image_bytes=b"", **kwargs):
        if not owner_id:
            raise RuntimeError("Owner is required for duplicate detection")
        sha256 = hashlib.sha256(image_bytes).hexdigest()
        perceptual_hash = self._phash(image_bytes)
        owner_hash = hashlib.sha256(owner_id.encode()).hexdigest()
        exclusive_start_key = None
        pages = 0
        exact = None
        best = None
        while pages < 10:
            query = {
                "KeyConditionExpression": "#owner = :owner",
                "ExpressionAttributeNames": {"#owner": "owner_hash"},
                "ExpressionAttributeValues": {":owner": owner_hash},
                "Limit": 100,
            }
            if exclusive_start_key:
                query["ExclusiveStartKey"] = exclusive_start_key
            page = self.table.query(**query)
            pages += 1
            for item in page.get("Items", []):
                if item.get("sha256") == sha256:
                    exact = item
                    break
                distance = self._hamming(perceptual_hash, item.get("perceptual_hash", ""))
                if distance <= self.perceptual_max_distance and (best is None or distance < best[1]):
                    best = (item, distance)
            if exact or not page.get("LastEvaluatedKey"):
                break
            exclusive_start_key = page["LastEvaluatedKey"]

        match = exact
        match_type = "exact_sha256" if exact else None
        perceptual_distance = 0 if exact else (best[1] if best else None)
        if not match and best:
            match = best[0]
            match_type = "perceptual_hash"

        if match:
            return DuplicateResult(
                is_duplicate=True,
                match_type=match_type,
                observation_id=observation_id,
                canonical_observation_id=match["observation_id"],
                perceptual_distance=perceptual_distance,
                independent_count_increment=0,
            )

        self.table.put_item(Item={
            "owner_hash": owner_hash,
            "observation_id": observation_id,
            "report_id": report_id,
            "sha256": sha256,
            "perceptual_hash": perceptual_hash,
        })
        return DuplicateResult(
            is_duplicate=False,
            match_type=None,
            observation_id=observation_id,
            canonical_observation_id=observation_id,
            perceptual_distance=None,
            independent_count_increment=1,
        )

    def close(self):
        pass


class DuplicateResult:
    def __init__(self, is_duplicate, match_type, observation_id, canonical_observation_id,
                 perceptual_distance, independent_count_increment):
        self.is_duplicate = is_duplicate
        self.match_type = match_type
        self.observation_id = observation_id
        self.canonical_observation_id = canonical_observation_id
        self.perceptual_distance = perceptual_distance
        self.independent_count_increment = independent_count_increment

    def to_dict(self):
        return {
            "is_duplicate": self.is_duplicate,
            "match_type": self.match_type,
            "observation_id": self.observation_id,
            "canonical_observation_id": self.canonical_observation_id,
            "perceptual_distance": self.perceptual_distance,
            "independent_count_increment": self.independent_count_increment,
        }
