from __future__ import annotations

import os
from typing import Any

import requests


class SupabaseResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def fetchone(self) -> dict[str, Any] | None:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return self.rows


class SupabaseDB:
    def __init__(self) -> None:
        self.url = os.environ["SUPABASE_URL"].rstrip("/")
        self.key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ[
            "SUPABASE_PUBLISHABLE_KEY"
        ]
        self.headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
        }

    def rest_headers(self, prefer: str | None = None) -> dict[str, str]:
        headers = dict(self.headers)
        headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def execute(
        self, sql: str, params: tuple[Any, ...] | list[Any] = ()
    ) -> SupabaseResult:
        normalized = " ".join(sql.lower().split())
        if normalized.startswith("select 1"):
            cert_id = params[0]
            response = requests.get(
                f"{self.url}/rest/v1/certificates",
                headers=self.headers,
                params={"cert_id": f"eq.{cert_id}", "select": "cert_id", "limit": "1"},
                timeout=20,
            )
            response.raise_for_status()
            return SupabaseResult(response.json())

        if normalized.startswith("select *"):
            if "where cert_id =" in normalized:
                cert_id = params[0]
                response = requests.get(
                    f"{self.url}/rest/v1/certificates",
                    headers=self.headers,
                    params={
                        "cert_id": f"eq.{cert_id}",
                        "select": "*",
                        "limit": "1",
                    },
                    timeout=20,
                )
            else:
                response = requests.get(
                    f"{self.url}/rest/v1/certificates",
                    headers=self.headers,
                    params={"select": "*", "order": "id.desc"},
                    timeout=20,
                )
            response.raise_for_status()
            return SupabaseResult(response.json())

        if normalized.startswith("insert into certificates"):
            columns = (
                "cert_id",
                "student_name",
                "course_name",
                "issue_date",
                "original_filename",
                "stored_filename",
                "file_ext",
                "created_at",
            )
            payload = dict(zip(columns, params))
            response = requests.post(
                f"{self.url}/rest/v1/certificates",
                headers=self.rest_headers("return=representation"),
                json=payload,
                timeout=20,
            )
            response.raise_for_status()
            return SupabaseResult(response.json())

        if normalized.startswith("update certificates"):
            original_filename, stored_filename, file_ext, cert_id = params
            response = requests.patch(
                f"{self.url}/rest/v1/certificates",
                headers=self.rest_headers(),
                params={"cert_id": f"eq.{cert_id}"},
                json={
                    "original_filename": original_filename,
                    "stored_filename": stored_filename,
                    "file_ext": file_ext,
                },
                timeout=20,
            )
            response.raise_for_status()
            return SupabaseResult([])

        if normalized.startswith("delete from certificates"):
            cert_id = params[0]
            response = requests.delete(
                f"{self.url}/rest/v1/certificates",
                headers=self.headers,
                params={"cert_id": f"eq.{cert_id}"},
                timeout=20,
            )
            response.raise_for_status()
            return SupabaseResult([])

        raise NotImplementedError(f"Unsupported SQL in Supabase mode: {sql}")

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None

    def upload(self, filename: str, data: bytes, content_type: str) -> None:
        response = requests.post(
            f"{self.url}/storage/v1/object/{os.environ.get('SUPABASE_BUCKET', 'certificates')}/{filename}",
            headers={
                **self.headers,
                "Content-Type": content_type,
                "x-upsert": "true",
            },
            data=data,
            timeout=60,
        )
        response.raise_for_status()

    def delete_file(self, filename: str) -> None:
        response = requests.delete(
            f"{self.url}/storage/v1/object/{os.environ.get('SUPABASE_BUCKET', 'certificates')}/{filename}",
            headers=self.headers,
            timeout=20,
        )
        if response.status_code not in (200, 404):
            response.raise_for_status()

    def public_file_url(self, filename: str) -> str:
        bucket = os.environ.get("SUPABASE_BUCKET", "certificates")
        return f"{self.url}/storage/v1/object/public/{bucket}/{filename}"
