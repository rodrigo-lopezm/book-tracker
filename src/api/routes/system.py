from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.cloud import CloudConfig
from src.api.dependencies import (
    get_cloud_config,
    get_current_user,
    get_update_service,
    require_admin_user,
)
from src.api.schemas import UpdateApplyResponse, UpdateStatusResponse
from src.api.updates import UpdateCheckSnapshot, UpdateService
from src.core.models import User

router = APIRouter(prefix="/api/system", tags=["system"])

CurrentUserDep = Annotated[User, Depends(get_current_user)]
AdminUserDep = Annotated[User, Depends(require_admin_user)]
CloudConfigDep = Annotated[CloudConfig, Depends(get_cloud_config)]
UpdateServiceDep = Annotated[UpdateService, Depends(get_update_service)]


def _build_update_response(
    *,
    snapshot: UpdateCheckSnapshot,
    current_user: User,
    cloud_config: CloudConfig,
    service: UpdateService,
) -> UpdateStatusResponse:
    can_trigger = (
        bool(service.config.webhook_url)
        and not cloud_config.official_cloud_mode
        and current_user.role == "admin"
    )
    return UpdateStatusResponse(
        current_version=snapshot.current_version,
        latest_version=snapshot.latest_version,
        update_available=snapshot.update_available,
        check_enabled=snapshot.check_enabled,
        status=snapshot.status,
        release_url=snapshot.release_url,
        published_at=snapshot.published_at,
        checked_at=snapshot.checked_at,
        can_trigger_update=can_trigger,
        error_message=snapshot.error_message,
    )


def _hidden_cloud_update_response(service: UpdateService) -> UpdateStatusResponse:
    return UpdateStatusResponse(
        current_version=service.current_version,
        latest_version=None,
        update_available=False,
        check_enabled=False,
        status="disabled",
        can_trigger_update=False,
    )


@router.get("/updates", response_model=UpdateStatusResponse)
def get_update_status(
    current_user: CurrentUserDep,
    cloud_config: CloudConfigDep,
    service: UpdateServiceDep,
) -> UpdateStatusResponse:
    if cloud_config.official_cloud_mode and current_user.role != "admin":
        return _hidden_cloud_update_response(service)
    snapshot = service.check_for_updates(force=False)
    return _build_update_response(
        snapshot=snapshot,
        current_user=current_user,
        cloud_config=cloud_config,
        service=service,
    )


@router.post("/updates/check", response_model=UpdateStatusResponse)
def refresh_update_status(
    current_user: CurrentUserDep,
    cloud_config: CloudConfigDep,
    service: UpdateServiceDep,
) -> UpdateStatusResponse:
    if cloud_config.official_cloud_mode and current_user.role != "admin":
        return _hidden_cloud_update_response(service)
    snapshot = service.check_for_updates(force=True)
    return _build_update_response(
        snapshot=snapshot,
        current_user=current_user,
        cloud_config=cloud_config,
        service=service,
    )


@router.post(
    "/updates/apply",
    response_model=UpdateApplyResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_server_update(
    admin_user: AdminUserDep,
    cloud_config: CloudConfigDep,
    service: UpdateServiceDep,
) -> UpdateApplyResponse:
    _ = admin_user
    if cloud_config.official_cloud_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Remote container updates are disabled in Official Cloud Mode.",
        )
    if not service.config.webhook_url:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "One-click server updates require configuring UPDATE_WEBHOOK_URL "
                "(e.g., Watchtower or Portainer webhook) in .env."
            ),
        )
    ok, message = service.trigger_update_webhook()
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=message,
        )
    return UpdateApplyResponse(triggered=True, message=message)
