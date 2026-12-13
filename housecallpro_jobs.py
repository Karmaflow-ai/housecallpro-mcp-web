#!/usr/bin/env python3
"""
Housecall Pro Jobs MCP Server

This server provides comprehensive job management functionality for Housecall Pro,
including job CRUD operations, line item management, scheduling, attachments,
notes, tags, and more.
"""

import json
import os
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

import httpx
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from housecallpro_auth import require_api_key
from housecallpro_write_journal import WriteRejected, guarded_write

# Load environment variables
load_dotenv()

# MCPServer server
mcp = MCPServer("Housecall Pro Jobs")

# Configuration
API_KEY = os.getenv("HOUSECALL_PRO_API_KEY")
API_BASE_URL = "https://api.housecallpro.com"


def get_headers() -> Dict[str, str]:
    """Get headers for API requests."""
    if not API_KEY:
        raise ValueError("Missing HOUSECALL_PRO_API_KEY environment variable")
    
    return {
        "Authorization": f"Token {API_KEY}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


async def make_api_request(
    method: str,
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    json_data: Optional[Any] = None,
    data: Optional[Any] = None,
    files: Optional[Any] = None,
    extra_headers: Optional[Dict[str, str]] = None,
    timeout: float = 30.0,
) -> Any:
    """Make an authenticated API request to Housecall Pro."""
    headers = get_headers()
    if extra_headers:
        headers.update(extra_headers)

    request_kwargs: Dict[str, Any] = {
        "headers": headers,
        "timeout": timeout,
    }
    if params:
        request_kwargs["params"] = params
    if json_data is not None:
        request_kwargs["json"] = json_data
    if data is not None:
        request_kwargs["data"] = data
    if files is not None:
        request_kwargs["files"] = files

    try:
        async with httpx.AsyncClient() as client:
            response = await client.request(
                method,
                f"{API_BASE_URL}{endpoint}",
                **request_kwargs,
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        error_detail: Any = None
        if exc.response is not None:
            try:
                error_detail = exc.response.json()
            except ValueError:
                error_detail = exc.response.text
        raise RuntimeError(
            f"Housecall Pro API {exc.response.status_code if exc.response else 'error'} "
            f"for {endpoint}: {error_detail}"
        ) from exc

    if not response.content:
        return {}

    content_type = response.headers.get("Content-Type", "")
    if "application/json" in content_type:
        return response.json()

    return {"raw_response": response.text}


# Job Management Tools

def check_time_range(start: str, end: str | None) -> None:
    """Validate ISO 8601 timestamps and the order of a supplied time range."""
    if "T" not in start or (end is not None and "T" not in end):
        raise ToolError("Supply ISO 8601 date and time values.")
    try:
        start_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if end is None:
            return
        end_at = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if end_at <= start_at:
            raise ToolError("The end time must be after the start time.")
    except (ValueError, TypeError) as exc:
        raise ToolError("Use ISO 8601 timestamps with consistent timezone offsets.") from exc


def _same_time(expected: str, actual: Any, local: Any, *, actual_is_utc: bool = False) -> bool:
    expected_at = datetime.fromisoformat(expected.replace("Z", "+00:00"))
    use_local = isinstance(local, str) and bool(local) and (expected_at.tzinfo is None or not actual)
    stored = local if use_local else actual
    if not isinstance(stored, str):
        return False
    try:
        saved_at = datetime.fromisoformat(stored.replace("Z", "+00:00"))
    except ValueError:
        return False
    if not use_local and actual_is_utc and saved_at.tzinfo is None:
        saved_at = saved_at.replace(tzinfo=timezone.utc)
    if use_local and expected_at.tzinfo is None:
        saved_at = saved_at.replace(tzinfo=None)
    return expected_at == saved_at


async def _intake_request(method, endpoint, *, action, json_data=None, params=None):
    """Surface bounded errors, including writes with an uncertain outcome."""
    is_write = method != "GET"
    unknown = f"{action} outcome unknown. Reconcile the Housecall Pro record before any retry."
    try:
        return await make_api_request(method, endpoint, json_data=json_data, params=params)
    except RuntimeError as exc:
        upstream_error = exc.__cause__
        if not isinstance(upstream_error, httpx.HTTPStatusError):
            raise
        status = upstream_error.response.status_code
        if is_write and (status >= 500 or status in (408, 409)):
            raise ToolError(f"{unknown} HTTP {status}.") from exc
        error = WriteRejected if is_write else ToolError
        raise error(f"{action} rejected by Housecall Pro (HTTP {status}).") from exc
    except (httpx.RequestError, ValueError) as exc:
        message = unknown if is_write else f"{action} could not be verified in Housecall Pro."
        raise ToolError(message) from exc


async def submit_intake_write(
    method, endpoint, *, action, json_data, operation_id, capability, target_id=None
):
    async def lookup_company():
        return await _intake_request("GET", "/company", action="Write company verification")

    async def submit():
        return await _intake_request(method, endpoint, action=action, json_data=json_data)

    return await guarded_write(
        operation_id, method, endpoint, json_data,
        company_lookup=lookup_company, submit=submit, target_id=target_id,
        credential=require_api_key() if os.getenv("HOUSECALLPRO_WRITE_CAPABILITIES_FILE") else None,
        capability=capability,
    )


def _object_id(record: Any) -> str | None:
    value = record.get("id") if isinstance(record, dict) else None
    return value if isinstance(value, str) and value else None


def _arrival_window_matches(requested: int | None, saved: Any) -> bool:
    return requested is None or (type(saved) in (int, float) and saved == requested)


def _job_schedule_issue(schedule, start, end, arrival_window):
    if not isinstance(schedule, dict) or any(
        value is not None and not _same_time(
            value, schedule.get(field), schedule.get(f"{field}_local"), actual_is_utc=True
        )
        for field, value in (("scheduled_start", start), ("scheduled_end", end))
    ):
        return "the requested schedule"
    if not _arrival_window_matches(arrival_window, schedule.get("arrival_window")):
        return "the requested arrival window"
    return None


def _job_creation_issue(job, customer_id, address_id, start, end, employee_ids, notes, arrival_window):
    if _object_id(job.get("customer")) != customer_id or _object_id(job.get("address")) != address_id:
        return "the requested customer and service address"
    if start:
        schedule_issue = _job_schedule_issue(job.get("schedule"), start, end, arrival_window)
        if schedule_issue:
            return schedule_issue
    if employee_ids and not set(employee_ids).issubset(
        {_object_id(employee) for employee in job.get("assigned_employees") or []}
    ):
        return "the requested employee assignment"
    if notes and not any(
        isinstance(note, dict) and note.get("content") == notes
        for note in job.get("notes") or []
    ):
        return "the requested job note"
    return None

@mcp.tool()
async def get_jobs(
    customer_id: Optional[str] = None,
    employee_id: Optional[str] = None,
    status: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    work_status: Optional[List[str]] = None,
    tags: Optional[str] = None,
    include_notes: Optional[bool] = None,
    include_line_items: Optional[bool] = None,
    include_photos: Optional[bool] = None,
    page_size: Optional[int] = None,
    page: Optional[int] = None,
    sort_by: Optional[str] = None,
    sort_direction: Optional[str] = None,
    created_after: Optional[str] = None,
    created_before: Optional[str] = None,
    updated_after: Optional[str] = None,
    updated_before: Optional[str] = None,
    scheduled_start_min: Optional[str] = None,
    scheduled_start_max: Optional[str] = None,
    scheduled_end_min: Optional[str] = None,
    scheduled_end_max: Optional[str] = None,
    expand: Optional[List[str]] = None,
) -> str:
    """
    Retrieve a list of jobs with optional filtering.
    
    Args:
        customer_id: Filter by customer ID
        employee_id: Filter by employee ID
        status: Filter by job status (scheduled, in_progress, completed, cancelled)
        date_start: Start date filter (YYYY-MM-DD format)
        date_end: End date filter (YYYY-MM-DD format)
        work_status: Filter by work status (array of strings, e.g. ["unscheduled", "scheduled"])
        tags: Filter by tags (comma-separated)
        include_notes: Include job notes in response
        include_line_items: Include line items in response
        include_photos: Include photos in response
        page_size: Number of results per page (default 25, max 100)
        page: Page number to retrieve
        sort_by: Field to sort by
        sort_direction: Sort direction (asc or desc)
        created_after: Return jobs created after this date (ISO 8601)
        created_before: Return jobs created before this date (ISO 8601)
        updated_after: Return jobs updated after this date (ISO 8601)
        updated_before: Return jobs updated before this date (ISO 8601)
        scheduled_start_min: Minimum scheduled start time (ISO 8601)
        scheduled_start_max: Maximum scheduled start time (ISO 8601)
        scheduled_end_min: Minimum scheduled end time (ISO 8601)
        scheduled_end_max: Maximum scheduled end time (ISO 8601)
        expand: Additional fields such as appointments
    """
    params = {}
    
    if customer_id:
        params["customer_id"] = customer_id
    if employee_id:
        params["employee_id"] = employee_id
        params["employee_ids[]"] = [employee_id]
    if status:
        params["status"] = status
    if date_start:
        params["date_start"] = date_start
    if date_end:
        params["date_end"] = date_end
    if work_status:
        params["work_status[]"] = work_status
    if sort_by:
        params["sort_by"] = sort_by
    if sort_direction:
        params["sort_direction"] = sort_direction
    if page:
        params["page"] = page
    if page_size:
        params["page_size"] = page_size
    if tags:
        params["tags"] = tags
    if created_after:
        params["created_after"] = created_after
    if created_before:
        params["created_before"] = created_before
    if updated_after:
        params["updated_after"] = updated_after
    if updated_before:
        params["updated_before"] = updated_before
    if scheduled_start_min:
        params["scheduled_start_min"] = scheduled_start_min
    if scheduled_start_max:
        params["scheduled_start_max"] = scheduled_start_max
    if scheduled_end_min:
        params["scheduled_end_min"] = scheduled_end_min
    if scheduled_end_max:
        params["scheduled_end_max"] = scheduled_end_max
    if expand:
        params["expand[]"] = expand
    
    try:
        result = await make_api_request("GET", "/jobs", params=params)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error getting jobs: {str(e)}"}, indent=2)


@mcp.tool()
async def get_job_by_id(job_id: str, expand: Optional[List[str]] = None) -> str:
    """
    Get detailed information about a specific job.
    
    Args:
        job_id: The ID of the job to retrieve
        expand: Additional fields such as appointments or attachments
    """
    try:
        params = {"expand[]": expand} if expand else None
        result = await make_api_request("GET", f"/jobs/{job_id}", params=params)
    except RuntimeError as exc:
        upstream_error = exc.__cause__
        if not isinstance(upstream_error, httpx.HTTPStatusError):
            raise
        status = upstream_error.response.status_code
        if status == 404:
            raise ToolError(f"Housecall Pro job not found (HTTP 404): {job_id}") from exc
        raise ToolError(f"Housecall Pro job lookup failed (HTTP {status}): {job_id}") from exc
    except httpx.RequestError as exc:
        raise ToolError("Could not reach Housecall Pro during the job lookup.") from exc
    return json.dumps(result, indent=2)


@mcp.tool()
async def create_job(
    customer_id: str,
    address_id: str,
    description: Optional[str] = None,
    tags: Optional[List[str]] = None,
    lead_source: Optional[str] = None,
    note_to_customer: Optional[str] = None,
    scheduled_start: Optional[str] = None,
    scheduled_end: Optional[str] = None,
    employee_ids: Optional[List[str]] = None,
    notes: Optional[str] = None,
    arrival_window: Optional[int] = None,
    work_status: Optional[str] = None,
    operation_id: Optional[str] = None,
) -> str:
    """
    Create one job at a verified saved service address. Reconcile any uncertain
    outcome by reading existing jobs before retrying. Creation may trigger
    Housecall Pro automations according to company settings.
    
    Args:
        customer_id: ID of the customer for this job (required)
        address_id: Confirmed Housecall Pro service address ID for this customer
        description: Legacy alias for notes, stored as a Housecall Pro job note
        tags: List of tags to apply to the job
        lead_source: Source of the lead
        note_to_customer: Unsupported. Omit this field.
        scheduled_start: ISO 8601 start time. Include the confirmed timezone offset.
        scheduled_end: ISO 8601 end time. Required when scheduled_start is supplied.
        employee_ids: List of employee IDs to assign to the job
        notes: Job note for the requested work. Housecall Pro controls visibility.
        arrival_window: Explicit arrival window in minutes. This is separate from job duration. Omit to use Housecall Pro's scheduling behavior.
        work_status: Legacy input. Omit it to let Housecall Pro derive the status.
        operation_id: Stable host-supplied ID for this action when managed writes are enabled
    """
    if not customer_id.strip() or not address_id.strip():
        raise ToolError("A customer ID and a confirmed saved service address ID are required.")
    if note_to_customer is not None:
        raise ToolError("Housecall Pro job creation does not support note_to_customer.")
    if notes is not None and description is not None and notes != description:
        raise ToolError("Supply notes or the legacy description with the same content.")
    notes = notes if notes is not None else description
    scheduling = scheduled_start is not None or scheduled_end is not None or arrival_window is not None
    if scheduling and (not scheduled_start or not scheduled_end):
        raise ToolError("Supply both scheduled_start and scheduled_end to schedule at creation.")
    if work_status not in (None, "needs_scheduling", "scheduled") or (
        work_status == "scheduled" and not scheduling
    ):
        raise ToolError("Housecall Pro derives job status from the schedule and work state.")
    if scheduling:
        check_time_range(scheduled_start, scheduled_end)
    if arrival_window is not None and arrival_window < 0:
        raise ToolError("Arrival window minutes must be zero or greater.")

    address = await _intake_request(
        "GET", f"/customers/{customer_id}/addresses/{address_id}", action="Service address lookup"
    )
    if _object_id(address) != address_id or address.get("type") != "service":
        raise ToolError("Housecall Pro did not confirm this customer's saved service address. No job was created.")

    data = {"customer_id": customer_id, "address_id": address_id}
    for key, value in (
        ("notes", notes), ("tags", tags), ("lead_source", lead_source),
        ("assigned_employee_ids", employee_ids),
    ):
        if value is not None:
            data[key] = value
    if scheduling:
        data["schedule"] = {"scheduled_start": scheduled_start, "scheduled_end": scheduled_end}
        if arrival_window is not None:
            data["schedule"]["arrival_window"] = arrival_window

    result = await submit_intake_write(
        "POST", "/jobs", action="Job creation", json_data=data, operation_id=operation_id,
        capability="jobs.create_job",
    )
    job_id = _object_id(result)
    if not job_id:
        raise ToolError("Job creation outcome unknown. Housecall Pro returned no job ID. Reconcile before retrying.")

    def issue(record):
        return _job_creation_issue(
            record, customer_id, address_id, scheduled_start, scheduled_end, employee_ids, notes, arrival_window
        )

    unverified = issue(result)
    if not unverified:
        return json.dumps(result, indent=2)
    try:
        saved = await _intake_request("GET", f"/jobs/{job_id}", action="Created job lookup")
    except ToolError as exc:
        raise ToolError(f"Job {job_id} was created. Could not verify {unverified}. Reconcile this job before continuing.") from exc
    if _object_id(saved) != job_id:
        raise ToolError(f"Job {job_id} was created. The read-back did not confirm its ID. Reconcile this job before continuing.")
    unverified = issue(saved)
    if unverified:
        raise ToolError(f"Job {job_id} was created. Housecall Pro did not confirm {unverified}. Reconcile this job before continuing.")
    return json.dumps(saved, indent=2)


# Job Attachments

@mcp.tool()
async def add_job_attachment(
    job_id: str,
    name: str,
    file_data: str,
    content_type: str = "application/octet-stream",
) -> str:
    """
    Add an attachment to a job.
    
    Args:
        job_id: ID of the job
        name: Name of the attachment
        file_data: Base64 encoded file data
        content_type: MIME type of the file
    """
    try:
        import base64
        file_bytes = base64.b64decode(file_data)
        
        files = {
            "attachment": (name, file_bytes, content_type)
        }
        
        result = await make_api_request("POST", f"/jobs/{job_id}/attachments", files=files)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error adding attachment to job {job_id}: {str(e)}"}, indent=2)


# Job Line Items

@mcp.tool()
async def get_job_line_items(job_id: str) -> str:
    """
    Get all line items for a job.
    
    Args:
        job_id: ID of the job
    """
    try:
        result = await make_api_request("GET", f"/jobs/{job_id}/line_items")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error getting line items for job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def add_job_line_item(
    job_id: str,
    name: str,
    quantity: float,
    price: float,
    unit: Optional[str] = None,
    description: Optional[str] = None,
    sku: Optional[str] = None,
) -> str:
    """
    Add a line item to a job.
    
    Args:
        job_id: ID of the job
        name: Name of the line item
        quantity: Quantity of the item
        price: Price per unit
        unit: Unit of measurement
        description: Description of the line item
        sku: SKU of the item
    """
    data = {
        "name": name,
        "quantity": quantity,
        "price": price,
    }
    
    if unit:
        data["unit"] = unit
    if description:
        data["description"] = description
    if sku:
        data["sku"] = sku
    
    try:
        result = await make_api_request("POST", f"/jobs/{job_id}/line_items", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error adding line item to job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def bulk_update_job_line_items(
    job_id: str,
    line_items: List[Dict[str, Any]],
) -> str:
    """
    Bulk update line items for a job.
    
    Args:
        job_id: ID of the job
        line_items: List of line item objects with updates
    """
    data = {
        "line_items": line_items
    }
    
    try:
        result = await make_api_request("PUT", f"/jobs/{job_id}/line_items", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error bulk updating line items for job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def update_job_line_item(
    job_id: str,
    line_item_id: str,
    name: Optional[str] = None,
    quantity: Optional[float] = None,
    price: Optional[float] = None,
    unit: Optional[str] = None,
    description: Optional[str] = None,
    sku: Optional[str] = None,
) -> str:
    """
    Update a single line item for a job.
    
    Args:
        job_id: ID of the job
        line_item_id: ID of the line item to update
        name: Name of the line item
        quantity: Quantity of the item
        price: Price per unit
        unit: Unit of measurement
        description: Description of the line item
        sku: SKU of the item
    """
    data = {}
    
    if name is not None:
        data["name"] = name
    if quantity is not None:
        data["quantity"] = quantity
    if price is not None:
        data["price"] = price
    if unit is not None:
        data["unit"] = unit
    if description is not None:
        data["description"] = description
    if sku is not None:
        data["sku"] = sku
    
    try:
        result = await make_api_request("PUT", f"/jobs/{job_id}/line_items/{line_item_id}", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error updating line item {line_item_id} for job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def delete_job_line_item(job_id: str, line_item_id: str) -> str:
    """
    Delete a line item from a job.
    
    Args:
        job_id: ID of the job
        line_item_id: ID of the line item to delete
    """
    try:
        result = await make_api_request("DELETE", f"/jobs/{job_id}/line_items/{line_item_id}")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error deleting line item {line_item_id} from job {job_id}: {str(e)}"}, indent=2)


# Job Scheduling

@mcp.tool()
async def update_job_schedule(
    job_id: str,
    scheduled_start: str,
    scheduled_end: Optional[str] = None,
    employee_ids: Optional[List[str]] = None,
    arrival_window_in_minutes: Optional[int] = None,
    notify: bool = False,
    notify_pro: bool = False,
    operation_id: Optional[str] = None,
) -> str:
    """
    Update the schedule for an existing job with at most one appointment.
    
    Args:
        job_id: ID of the job
        scheduled_start: Scheduled start time (ISO 8601)
        scheduled_end: Scheduled end time (ISO 8601)
        employee_ids: Employee IDs to assign. Omit to leave assignment to Housecall Pro.
        arrival_window_in_minutes: Explicit arrival window in minutes. This is separate from job duration. Omit to use Housecall Pro's scheduling behavior.
        notify: Ask Housecall Pro to notify the customer
        notify_pro: Ask Housecall Pro to notify the employee
        operation_id: Stable host-supplied ID for this action when managed writes are enabled
    """
    check_time_range(scheduled_start, scheduled_end)
    if arrival_window_in_minutes is not None and arrival_window_in_minutes < 0:
        raise ToolError("Arrival window minutes must be zero or greater.")
    job = await _intake_request(
        "GET", f"/jobs/{job_id}", action="Job schedule preflight", params={"expand[]": ["appointments"]}
    )
    if _object_id(job) != job_id:
        raise ToolError("Housecall Pro did not confirm the job ID. No schedule change was requested.")
    schedule = job.get("schedule") or {}
    if not isinstance(schedule, dict):
        raise ToolError("Housecall Pro returned an invalid schedule. No schedule change was requested.")
    appointments = job.get("appointments", schedule.get("appointments"))
    if not isinstance(appointments, list):
        expanded = await _intake_request(
            "GET", f"/jobs/{job_id}/appointments", action="Job appointment lookup"
        )
        appointments = expanded.get("appointments") if isinstance(expanded, dict) else None
        if not isinstance(appointments, list):
            raise ToolError("Could not verify the job's appointments. No schedule change was requested.")
    if len(appointments) > 1:
        raise ToolError("This job has multiple appointments. Select the appointment and update it by ID.")

    data = {"start_time": scheduled_start, "notify": notify, "notify_pro": notify_pro}
    if scheduled_end is not None:
        data["end_time"] = scheduled_end
    if arrival_window_in_minutes is not None:
        data["arrival_window_in_minutes"] = arrival_window_in_minutes
    if employee_ids is not None:
        data["dispatched_employees"] = [{"employee_id": employee_id} for employee_id in employee_ids]

    result = await submit_intake_write(
        "PUT", f"/jobs/{job_id}/schedule", action=f"Schedule update for job {job_id}",
        json_data=data, operation_id=operation_id, capability="jobs.update_job_schedule", target_id=job_id,
    )
    if (
        isinstance(result, dict)
        and _same_time(scheduled_start, result.get("start_time"), None)
        and (scheduled_end is None or _same_time(scheduled_end, result.get("end_time"), None))
        and _arrival_window_matches(arrival_window_in_minutes, result.get("arrival_window_minutes"))
    ):
        return json.dumps(result, indent=2)

    try:
        saved = await _intake_request("GET", f"/jobs/{job_id}", action="Updated job schedule lookup")
    except ToolError as exc:
        raise ToolError(f"Could not verify the saved schedule for job {job_id}. Read the job before retrying.") from exc
    if _object_id(saved) != job_id:
        raise ToolError(f"The schedule read-back did not confirm job {job_id}. Read the job before retrying.")

    saved_schedule = saved.get("schedule")
    issue = _job_schedule_issue(saved_schedule, scheduled_start, scheduled_end, arrival_window_in_minutes)
    if issue:
        raise ToolError(f"Housecall Pro did not confirm {issue} for job {job_id}. Read the job before retrying.")
    confirmed = {
        "start_time": scheduled_start,
        "end_time": scheduled_end or saved_schedule.get("scheduled_end"),
        "arrival_window_minutes": saved_schedule.get("arrival_window"),
        "assigned_employees": saved.get("assigned_employees"),
        "appointments": saved.get("appointments", saved_schedule.get("appointments")),
    }
    return json.dumps({key: value for key, value in confirmed.items() if value is not None}, indent=2)


@mcp.tool()
async def delete_job_schedule(job_id: str) -> str:
    """
    Remove the schedule from a job.
    
    Args:
        job_id: ID of the job
    """
    try:
        result = await make_api_request("DELETE", f"/jobs/{job_id}/schedule")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error deleting schedule for job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def dispatch_job_to_employees(
    job_id: str,
    employee_ids: List[str],
    operation_id: Optional[str] = None,
) -> str:
    """
    Dispatch a job to specific employees.
    
    Args:
        job_id: ID of the job
        employee_ids: List of employee IDs to dispatch the job to
        operation_id: Stable host-supplied ID for this action when managed writes are enabled
    """
    data = {"dispatched_employees": [{"employee_id": employee_id} for employee_id in employee_ids]}
    result = await submit_intake_write(
        "PUT", f"/jobs/{job_id}/dispatch", action=f"Dispatch update for job {job_id}",
        json_data=data, operation_id=operation_id, capability="jobs.dispatch_job_to_employees", target_id=job_id,
    )
    return json.dumps(result, indent=2)


# Job Input Materials

@mcp.tool()
async def get_job_input_materials(job_id: str) -> str:
    """
    Get all input materials for a job.
    
    Args:
        job_id: ID of the job
    """
    try:
        result = await make_api_request("GET", f"/jobs/{job_id}/input_materials")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error getting input materials for job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def bulk_update_job_input_materials(
    job_id: str,
    input_materials: List[Dict[str, Any]],
) -> str:
    """
    Bulk update input materials for a job.
    
    Args:
        job_id: ID of the job
        input_materials: List of input material objects with updates
    """
    data = {
        "input_materials": input_materials
    }
    
    try:
        result = await make_api_request("PUT", f"/jobs/{job_id}/input_materials", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error bulk updating input materials for job {job_id}: {str(e)}"}, indent=2)


# Job Tags

@mcp.tool()
async def add_job_tag(job_id: str, tag: str) -> str:
    """
    Add a tag to a job.
    
    Args:
        job_id: ID of the job
        tag: Tag to add to the job
    """
    data = {
        "tag": tag
    }
    
    try:
        result = await make_api_request("POST", f"/jobs/{job_id}/tags", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error adding tag to job {job_id}: {str(e)}"}, indent=2)


@mcp.tool()
async def remove_job_tag(job_id: str, tag: str) -> str:
    """
    Remove a tag from a job.
    
    Args:
        job_id: ID of the job
        tag: Tag to remove from the job
    """
    try:
        result = await make_api_request("DELETE", f"/jobs/{job_id}/tags/{tag}")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error removing tag from job {job_id}: {str(e)}"}, indent=2)


# Job Notes

@mcp.tool()
async def add_job_note(
    job_id: str,
    content: str,
    note_type: Optional[str] = None,
    operation_id: Optional[str] = None,
) -> str:
    """
    Add a Housecall Pro job note. The API does not expose note visibility.
    
    Args:
        job_id: ID of the job
        content: Note content
        note_type: Legacy internal label. Omit for new calls. Customer-visible delivery is unsupported.
        operation_id: Stable host-supplied ID for this action when managed writes are enabled
    """
    if not content.strip():
        raise ToolError("Job note content is required.")
    if note_type not in (None, "internal"):
        raise ToolError("Housecall Pro's job notes API cannot select note visibility or deliver a message.")
    result = await submit_intake_write(
        "POST", f"/jobs/{job_id}/notes", action=f"Note creation for job {job_id}",
        json_data={"content": content}, operation_id=operation_id, capability="jobs.add_job_note", target_id=job_id,
    )
    if not _object_id(result) or result.get("content") != content:
        raise ToolError(f"Housecall Pro did not confirm the note for job {job_id}. Read the job notes before retrying.")
    return json.dumps(result, indent=2)


@mcp.tool()
async def delete_job_note(job_id: str, note_id: str) -> str:
    """
    Delete a note from a job.
    
    Args:
        job_id: ID of the job
        note_id: ID of the note to delete
    """
    try:
        result = await make_api_request("DELETE", f"/jobs/{job_id}/notes/{note_id}")
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error deleting note {note_id} from job {job_id}: {str(e)}"}, indent=2)


# Job Links

@mcp.tool()
async def create_job_link(
    job_id: str,
    url: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
) -> str:
    """
    Create a link associated with a job.
    
    Args:
        job_id: ID of the job
        url: URL of the link
        name: Name/title for the link
        description: Description of the link
    """
    data = {
        "url": url,
    }
    
    if name:
        data["name"] = name
    if description:
        data["description"] = description
    
    try:
        result = await make_api_request("POST", f"/jobs/{job_id}/links", json_data=data)
        return json.dumps(result, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Error creating link for job {job_id}: {str(e)}"}, indent=2)


if __name__ == "__main__":
    # Verify environment variables
    if not API_KEY:
        print("Error: HOUSECALL_PRO_API_KEY environment variable is required")
        exit(1)
    
    # Run the server
    mcp.run() 
