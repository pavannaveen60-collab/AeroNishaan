from unittest.mock import Mock
from decimal import Decimal

import pytest

from backend.aws_integration.dynamodb import (
    DynamoDBStorage,
    dynamodb_safe
)


def test_create_report():
    resource = Mock()
    storage = DynamoDBStorage(resource)

    result = storage.create_report({
        "report_id": "report-001"
    })

    assert result["status"] == "uploaded"
    storage.reports.put_item.assert_called_once()


def test_get_report():
    storage = DynamoDBStorage(Mock())

    storage.reports.get_item.return_value = {
        "Item": {
            "report_id": "report-001"
        }
    }

    result = storage.get_report("report-001")

    assert result["report_id"] == "report-001"


def test_update_status():
    storage = DynamoDBStorage(Mock())

    storage.update_report_status(
        "report-001",
        "processing",
        "accepted"
    )

    storage.reports.update_item.assert_called_once()


def test_invalid_status():
    storage = DynamoDBStorage(Mock())

    with pytest.raises(ValueError):
        storage.update_report_status(
            "report-001",
            "processing",
            "invalid"
        )


def test_create_incident():
    storage = DynamoDBStorage(Mock())

    result = storage.create_incident({
        "incident_id": "incident-001",
        "category": "smoke"
    })

    assert result["incident_id"] == "incident-001"
    storage.incidents.put_item.assert_called_once()


def test_get_incident():
    storage = DynamoDBStorage(Mock())

    storage.incidents.get_item.return_value = {
        "Item": {
            "incident_id": "incident-001"
        }
    }

    result = storage.get_incident("incident-001")

    assert result["incident_id"] == "incident-001"


def test_decimal_conversion():

    result = dynamodb_safe({
        "latitude": 22.31
    })

    assert result["latitude"] == Decimal("22.31")