"""Housecall Pro appointments, scoped to an existing job."""

import json

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from housecallpro_jobs import _intake_request, _object_id, _same_time, check_time_range, submit_intake_write

mcp = MCPServer("Housecall Pro Appointments")


@mcp.tool()
async def get_appointments(job_id: str) -> str:
    """List appointments for the specified Housecall Pro job."""
    result = await _intake_request("GET", f"/jobs/{job_id}/appointments", action="Appointment lookup")
    return json.dumps(result, indent=2)


async def _write_appointment(
    method: str,
    job_id: str,
    start_time: str,
    end_time: str,
    employee_ids: list[str],
    arrival_window_minutes: int | None,
    appointment_id: str | None = None,
    operation_id: str | None = None,
) -> str:
    check_time_range(start_time, end_time)
    data = {
        "start_time": start_time,
        "end_time": end_time,
        "dispatched_employees_ids": employee_ids,
    }
    if arrival_window_minutes is not None:
        if arrival_window_minutes < 0:
            raise ToolError("Arrival window minutes must be zero or greater.")
        data["arrival_window_minutes"] = arrival_window_minutes

    endpoint = f"/jobs/{job_id}/appointments"
    if appointment_id is not None:
        endpoint += f"/{appointment_id}"
    result = await submit_intake_write(
        method, endpoint, action=f"Appointment write for job {job_id}",
        json_data=data, operation_id=operation_id, target_id=job_id,
        capability="appointments.update_appointment" if method == "PUT" else "appointments.create_appointment",
    )
    saved_id = _object_id(result)
    if (
        not saved_id
        or (appointment_id is not None and saved_id != appointment_id)
        or not _same_time(start_time, result.get("start_time"), None)
        or not _same_time(end_time, result.get("end_time"), None)
    ):
        raise ToolError(
            f"Housecall Pro did not confirm the requested appointment for job {job_id}. "
            "List the job's appointments before retrying."
        )
    return json.dumps(result, indent=2)


@mcp.tool()
async def create_appointment(
    job_id: str,
    start_time: str,
    end_time: str,
    employee_ids: list[str],
    arrival_window_minutes: int | None = None,
    operation_id: str | None = None,
) -> str:
    """Add an appointment to an existing job. Supply ISO 8601 times and an explicit employee ID list."""
    return await _write_appointment(
        "POST", job_id, start_time, end_time, employee_ids, arrival_window_minutes, operation_id=operation_id
    )


@mcp.tool()
async def update_appointment(
    job_id: str,
    appointment_id: str,
    start_time: str,
    end_time: str,
    employee_ids: list[str],
    arrival_window_minutes: int | None = None,
    operation_id: str | None = None,
) -> str:
    """Update an appointment on an existing job. Supply both ISO 8601 times and the full employee ID list."""
    return await _write_appointment(
        "PUT", job_id, start_time, end_time, employee_ids, arrival_window_minutes, appointment_id, operation_id
    )


@mcp.tool()
async def delete_appointment(job_id: str, appointment_id: str) -> str:
    """Delete the specified appointment from an existing job."""
    result = await _intake_request(
        "DELETE", f"/jobs/{job_id}/appointments/{appointment_id}", action=f"Appointment deletion for job {job_id}"
    )
    return json.dumps(result, indent=2)


if __name__ == "__main__":
    mcp.run()
