import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3

from .config import AWS_REGION


VALID_STATUSES = {
    "uploaded",
    "queued",
    "processing",
    "accepted",
    "rejected",
    "retake",
    "review",
    "failed"
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def dynamodb_safe(value):

    if isinstance(value, float):
        return Decimal(str(value))

    if isinstance(value, dict):
        return {
            key: dynamodb_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            dynamodb_safe(item)
            for item in value
        ]

    return value


class DynamoDBStorage:

    def __init__(self, resource=None):

        self.resource = resource or boto3.resource(
            "dynamodb",
            region_name=AWS_REGION
        )

        self.reports = self.resource.Table(
            os.getenv("DYNAMODB_REPORTS_TABLE")
            or "AeroNishaanReports"
        )

        self.incidents = self.resource.Table(
            os.getenv("DYNAMODB_INCIDENTS_TABLE")
            or "AeroNishaanIncidents"
        )

    def create_report(self, report):

        item = {
            **report,
            "status": "uploaded",
            "created_at": utc_now(),
            "updated_at": utc_now()
        }

        if not item.get("report_id"):
            raise ValueError("report_id required")

        self.reports.put_item(
            Item=dynamodb_safe(item),
            ConditionExpression="attribute_not_exists(report_id)"
        )

        return item

    def get_report(self, report_id):

        response = self.reports.get_item(
            Key={"report_id": report_id}
        )

        return response.get("Item")

    def update_report_status(
        self,
        report_id,
        expected_status,
        new_status
    ):

        if (
            expected_status not in VALID_STATUSES
            or new_status not in VALID_STATUSES
        ):
            raise ValueError("Invalid report status")

        return self.reports.update_item(
            Key={"report_id": report_id},
            UpdateExpression=(
                "SET #status = :new, updated_at = :updated"
            ),
            ConditionExpression=(
                "attribute_exists(report_id) "
                "AND #status = :expected"
            ),
            ExpressionAttributeNames={
                "#status": "status"
            },
            ExpressionAttributeValues={
                ":expected": expected_status,
                ":new": new_status,
                ":updated": utc_now()
            },
            ReturnValues="ALL_NEW"
        )

    def create_incident(self, incident):

        if not incident.get("incident_id"):
            raise ValueError("incident_id required")

        item = {
            **incident,
            "created_at": utc_now(),
            "updated_at": utc_now()
        }

        self.incidents.put_item(
            Item=dynamodb_safe(item),
            ConditionExpression="attribute_not_exists(incident_id)"
        )

        return item

    def get_incident(self, incident_id):

        response = self.incidents.get_item(
            Key={"incident_id": incident_id}
        )

        return response.get("Item")