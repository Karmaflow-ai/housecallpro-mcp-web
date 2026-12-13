#!/usr/bin/env python3
"""
Housecall Pro Estimates MCP Server

This server provides estimate management functionality for Housecall Pro,
including CRUD operations for estimates.
"""

import os
from typing import Optional, Dict, Any, List
import json
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from housecallpro_jobs import _intake_request, _object_id, submit_intake_write

# Load environment variables
load_dotenv()

# MCPServer server
mcp = MCPServer("Housecall Pro Estimates")

# Configuration
API_KEY = os.getenv("HOUSECALL_PRO_API_KEY")
API_BASE_URL = "https://api.housecallpro.com"

if not API_KEY:
    raise ValueError("HOUSECALL_PRO_API_KEY environment variable is required")


def get_headers() -> Dict[str, str]:
    """Get headers for API requests."""
    return {
        "Authorization": f"Token {API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }


def make_api_request(method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
    """Make an API request to Housecall Pro."""
    url = f"{API_BASE_URL}/{endpoint.lstrip('/')}"
    
    # Add headers
    headers = get_headers()
    if 'headers' in kwargs:
        headers.update(kwargs.pop('headers'))
    
    try:
        with httpx.Client() as client:
            response = client.request(method, url, headers=headers, **kwargs)
            response.raise_for_status()
            return response.json() if response.content else {}
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": f"HTTP {e.response.status_code}: {e.response.text}"}, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Request failed: {str(e)}"}, indent=2)


@mcp.tool()
async def get_estimates(
    page: Optional[int] = 1,
    page_size: Optional[int] = 50,
    customer_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> str:
    """
    Retrieve estimates from Housecall Pro.
    
    Args:
        page: Page number for pagination (default: 1)
        page_size: Number of results per page (default: 50, max: 200)
        customer_id: Filter by customer ID
        start_date: Filter estimates created after this date (YYYY-MM-DD format)
        end_date: Filter estimates created before this date (YYYY-MM-DD format)
    
    Returns:
        JSON string containing the estimates data
    """
    params = {
        "page": page if page is not None else 1,
        "page_size": min(page_size if page_size is not None else 50, 200)
    }
    
    if customer_id:
        params["customer_id"] = customer_id
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    
    result = await _intake_request("GET", "/estimates", action="Estimate list", params=params)
    return json.dumps(result, indent=2)


@mcp.tool()
async def get_estimate_by_id(estimate_id: str) -> str:
    """Read the estimate by API ID, including its saved options and approval statuses.

    Use get_estimate_option_line_items for the items saved on a specific option.
    """
    endpoint = f"/estimates/{quote(estimate_id, safe='')}"
    result = await _intake_request("GET", endpoint, action="Estimate lookup")
    if _object_id(result) != estimate_id:
        raise ToolError("Housecall Pro did not verify the requested estimate ID.")
    return json.dumps(result, indent=2)


@mcp.tool()
async def get_estimate_option_line_items(
    estimate_id: str,
    option_id: str,
    page: int = 1,
    page_size: int = 10,
) -> str:
    """List saved line items for one estimate option with Housecall Pro pagination.

    Housecall Pro can return tax and discount rows alongside service and material
    rows. Use each row's kind to interpret it. Pagination counts all returned rows.

    Args:
        estimate_id: Estimate API ID from Housecall Pro estimate lookup.
        option_id: Saved option ID from that estimate's options.
        page: Page to read (starts at 1).
        page_size: Maximum number of items to request on this page.
    """
    for record_id in (estimate_id, option_id):
        if not record_id.strip() or record_id in (".", ".."):
            raise ToolError("Provide the estimate and option API IDs from Housecall Pro.")
    if page < 1 or page_size < 1:
        raise ToolError("Page and page size must be positive.")

    estimate = quote(estimate_id, safe="")
    option = quote(option_id, safe="")
    result = await _intake_request(
        "GET", f"/estimates/{estimate}/options/{option}/line_items",
        action="Estimate option line item lookup", params={"page": page, "page_size": page_size},
    )
    if not isinstance(result, dict) or not isinstance(result.get("line_items"), list):
        raise ToolError("Housecall Pro did not return a line item list for this option.")
    return json.dumps(result, indent=2)


@mcp.tool()
async def create_draft_estimate(
    customer_id: str,
    address_id: str,
    option_name: str,
    operation_id: str,
    note: Optional[str] = None,
) -> str:
    """Create an unscheduled estimate with one unpriced option at a verified service address.

    This action requests estimate creation only. Housecall Pro controls the saved status.
    Use the returned estimate ID to verify the saved record. Reconcile an uncertain
    result using that ID or the verified customer's estimate list before another write.

    Args:
        customer_id: Confirmed Housecall Pro customer ID.
        address_id: Confirmed saved service address ID for this customer.
        option_name: Name of the initial unpriced estimate option.
        operation_id: Stable host-supplied ID for this estimate creation.
        note: Optional permitted scope summary for the estimate.
    """
    if not customer_id.strip() or not address_id.strip() or not option_name.strip():
        raise ToolError("A customer ID, saved service address ID, and option name are required.")
    customer = quote(customer_id, safe="")
    address = quote(address_id, safe="")
    service_address = await _intake_request(
        "GET", f"/customers/{customer}/addresses/{address}", action="Estimate service address lookup"
    )
    if _object_id(service_address) != address_id or service_address.get("type") != "service":
        raise ToolError("Housecall Pro did not confirm this customer's saved service address. No estimate was created.")

    payload = {
        "customer_id": customer_id,
        "address_id": address_id,
        "options": [{"name": option_name, "line_items": []}],
    }
    if note is not None:
        payload["note"] = note

    result = await submit_intake_write(
        "POST", "/estimates", action="Draft estimate creation", json_data=payload,
        operation_id=operation_id, capability="estimates.create_draft_estimate",
    )
    estimate_id = _object_id(result)
    if not estimate_id:
        raise ToolError("Estimate creation outcome unknown. Housecall Pro returned no estimate ID. Reconcile before retrying.")

    def matches(record):
        return (
            _object_id(record) == estimate_id
            and (record.get("customer_id") or _object_id(record.get("customer"))) == customer_id
            and (record.get("address_id") or _object_id(record.get("address"))) == address_id
            and any(_object_id(option) and option.get("name") == option_name for option in record.get("options") or [])
        )

    if not matches(result):
        try:
            saved = await _intake_request(
                "GET", f"/estimates/{quote(estimate_id, safe='')}", action="Created estimate lookup"
            )
        except ToolError as exc:
            raise ToolError(f"Estimate {estimate_id} was created. Read-back failed. Reconcile it before retrying.") from exc
        if not matches(saved):
            raise ToolError(f"Estimate {estimate_id} was created. Its customer, saved address, or option was not confirmed. Reconcile it before retrying.")
        result = saved
    return json.dumps(result, indent=2)


@mcp.tool()
def create_estimate(
    customer_id: str,
    employee_id: str,
    line_items: List[Dict[str, Any]],
    notes: Optional[str] = None,
    work_status: Optional[str] = None
) -> str:
    """
    Create a new estimate in Housecall Pro.
    
    Args:
        customer_id: ID of the customer (required)
        employee_id: ID of the employee creating the estimate (required)
        line_items: List of line items for the estimate (required)
        notes: Additional notes for the estimate
        work_status: Status of the work (e.g., "pending", "approved", "declined")
    
    Returns:
        JSON string containing the created estimate data
    """
    if os.getenv("HOUSECALLPRO_WRITE_CAPABILITIES_FILE"):
        raise ToolError("Use estimates.create_draft_estimate for this managed connection.")
    data = {
        "customer_id": customer_id,
        "employee_id": employee_id,
        "line_items": line_items
    }
    
    if notes:
        data["notes"] = notes
    if work_status:
        data["work_status"] = work_status
    
    result = make_api_request("POST", "estimates", json=data)
    return json.dumps(result, indent=2)


@mcp.tool()
def add_estimate_option_note(
    estimate_id: str,
    option_id: str,
    content: str
) -> str:
    """
    Create a new estimate option note.
    
    Args:
        estimate_id: ID of the estimate (required)
        option_id: ID of the estimate option (required)
        content: Note content (required)
    
    Returns:
        JSON string containing the created note with id and content
    """
    if os.getenv("HOUSECALLPRO_WRITE_CAPABILITIES_FILE"):
        raise ToolError("This managed connection does not support estimate option note writes.")
    data = {
        "content": content
    }
    
    result = make_api_request("POST", f"estimates/{estimate_id}/options/{option_id}/notes", json=data)
    return json.dumps(result, indent=2)


if __name__ == "__main__":
    mcp.run()
