"""Private configuration, authoritative projection and bounded Odoo XML-RPC."""

import base64
from dataclasses import dataclass, field
import hashlib
import http.client
import json
import multiprocessing
import os
from pathlib import Path
import re
import ssl
import stat
import time
import unicodedata
from urllib.parse import urlsplit
import xmlrpc.client


MODEL = "my_3d_quote.installation"
REFERENCE = re.compile(r"[0-9a-f]{32}")
SHA256 = re.compile(r"[0-9a-f]{64}")
WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
MAX_RESPONSE = 32 * 1024
MAX_PAYLOAD = 16 * 1024
MAX_STL_BYTES = 50 * 1024 * 1024
CHUNK_BYTES = 128 * 1024
READ_WINDOW_BYTES = 8 * CHUNK_BYTES
CONFLICT_CODES = {"request_payload_changed", "request_identity_changed", "estimate_payload_changed"}


def sanitize_stl_filename(raw_filename):
    """Return a safe <=255-character STL basename or None if not an STL name."""
    if not isinstance(raw_filename, str):
        return None
    name = raw_filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = WINDOWS_DRIVE.sub("", name)
    name = "".join(
        char for char in name
        if char.isprintable() and unicodedata.category(char) not in ("Cc", "Cs")
    ).strip()
    if not name.lower().endswith(".stl"):
        return None
    stem, suffix = name[:-4].replace(":", "_").strip(), name[-4:]
    if not stem.strip(". "):
        stem = "model"
    if len(stem) > 251:
        stem = stem[:251].rstrip()
        if not stem.strip(". "):
            stem = "model"
    return f"{stem}{suffix}"


@dataclass(frozen=True)
class Destination:
    origin: str
    database: str
    login: str
    api_key: str = field(repr=False)
    installation: str

    @property
    def fingerprint(self):
        target = json.dumps([self.origin, self.database, self.installation], separators=(",", ":"))
        return hashlib.sha256(target.encode()).hexdigest()


def read_destination(path, environment):
    """Read exactly one owner-only secret, keeping its values out of errors."""
    try:
        if environment not in {"development", "production"} or not path or not Path(path).is_absolute():
            raise ValueError
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as secret:
            info = os.fstat(secret.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_nlink != 1 or info.st_mode & 0o077):
                raise ValueError
            raw = secret.read(8193)
        if len(raw) > 8192:
            raise ValueError

        def unique_object(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise ValueError
            return obj

        data = json.loads(raw, object_pairs_hook=unique_object)
        keys = {"url", "database", "login", "api_key", "installation_reference"}
        if type(data) is not dict or set(data) != keys:
            raise ValueError
        if any(type(value) is not str or not value or len(value) > 512
               or any(not char.isascii() or not 33 <= ord(char) <= 126 for char in value)
               for value in data.values()):
            raise ValueError
        if (not REFERENCE.fullmatch(data["installation_reference"])
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,63}", data["database"])):
            raise ValueError
        url = urlsplit(data["url"])
        if (url.scheme not in {"http", "https"} or (environment == "production" and url.scheme != "https")
                or not url.hostname or not re.fullmatch(r"[a-z0-9.:-]+", url.hostname)
                or url.username is not None or url.password is not None or url.path not in {"", "/"}
                or "?" in data["url"] or "#" in data["url"] or url.port == 0):
            raise ValueError
        host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
        default_port = 443 if url.scheme == "https" else 80
        origin = f"{url.scheme}://{host}"
        if url.port and url.port != default_port:
            origin += f":{url.port}"
        return Destination(origin, data["database"], data["login"], data["api_key"], data["installation_reference"])
    except (OSError, ValueError, UnicodeError, RecursionError):
        raise ValueError("Invalid private Odoo destination configuration.") from None


def _scalar(value):
    if type(value) not in (str, int, float, bool):
        raise ValueError("Invalid persisted field.")
    return value


def _fields(source, keys):
    return {key: _scalar(source[key]) for key in keys.split()}


def prepare_payload(request_id, estimate_reference, kind, configuration_revision,
                    contact_json, snapshot_json, installation, has_file):
    """Project only persisted values allowed by the independent addon contract."""
    contact = json.loads(contact_json)
    snapshot = json.loads(snapshot_json)
    estimate = snapshot["estimate"]
    if (kind not in {"email_estimate", "manufacturing_quote"}
            or snapshot["schema_version"] != 1 or estimate["status"] != "estimated"
            or not all(REFERENCE.fullmatch(value) for value in (request_id, estimate_reference,
                                                                configuration_revision, installation))):
        raise ValueError("Invalid persisted delivery data.")
    submitted = _fields(contact, "email privacy_notice_version privacy_acknowledged privacy_recorded_at marketing_consent")
    allowed = ("full_name", "company", "phone", "additional_requirements") if kind == "manufacturing_quote" else ("full_name",)
    submitted.update({key: _scalar(contact[key]) for key in allowed if key in contact})
    if contact.get("attribution") is not None:
        attribution = contact["attribution"]
        submitted["attribution"] = {key: _scalar(attribution[key]) for key in (
            "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        ) if key in attribution}
    slicing, orientation = estimate["slicing"], estimate["orientation"]
    provenance = snapshot["provenance"]
    slicer = provenance["slicer"]
    slicer_info = _fields(slicer, "name")
    if slicer.get("build") is not None:
        slicer_info["build"] = _fields(slicer["build"], "version architecture")
    if slicer.get("runtime_filament_sha256") is not None:
        slicer_info["runtime_filament_sha256"] = _scalar(slicer["runtime_filament_sha256"])
    payload = {
        "schema_version": 1,
        "installation_reference": installation,
        "estimate_reference": estimate_reference,
        "request_reference": request_id,
        "kind": kind,
        "contact": submitted,
        "estimate": {
            **_fields(estimate, "material quality quantity"),
            "machine_id": _scalar(estimate["machine_selection"]["selected_machine"]["id"]),
            "dimensions_mm": _fields(orientation["dimensions_mm"], "x y z"),
            "rotation_degrees": _fields(orientation["rotation_degrees"], "x y z"),
            **_fields(slicing, "print_time_seconds filament_g"),
            **{key: _scalar(slicing[key]) for key in ("filament_mm", "filament_cm3") if slicing.get(key) is not None},
            "price": _scalar(estimate["pricing"]["selling_price_eur"]),
            "currency": _scalar(snapshot["currency"]),
            "configuration_revision": configuration_revision,
            "original_stl": _fields(snapshot["original_stl"], "sha256 size_bytes"),
            "provenance": {
                "application": _fields(provenance["application"], "version source_sha256"),
                "technical_configuration_sha256": _scalar(provenance["technical_configuration_sha256"]),
                "profiles_sha256": _fields(provenance["profiles_sha256"], "printer process filament"),
                "slicer": slicer_info,
            },
        },
    }
    # Project an authoritative sanitized basename only when captured with the request.
    if kind == "manufacturing_quote":
        raw_filename = snapshot["original_stl"].get("filename")
        if raw_filename is not None:
            clean_filename = sanitize_stl_filename(raw_filename)
            if clean_filename is None or clean_filename != raw_filename:
                raise ValueError("Invalid persisted STL filename.")
            payload["original_filename"] = clean_filename
        if has_file:
            payload["manufacturing_file_reference"] = request_id
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode()) > MAX_PAYLOAD:
        raise ValueError("Persisted delivery exceeds its payload budget.")
    # Validate XML-RPC encodability before the event becomes eligible to send.
    xmlrpc.client.dumps((payload,))
    return encoded


class RpcFailure(Exception):
    """Carry one fixed operational code, never a remote fault string."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _request(destination, service, method, params, timeout):
    url = urlsplit(destination.origin)
    if url.scheme == "https":
        connection = http.client.HTTPSConnection(url.hostname, url.port, timeout=timeout,
                                                 context=ssl.create_default_context())
    else:
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=timeout)
    try:
        body = xmlrpc.client.dumps(params, methodname=method, encoding="utf-8").encode()
        connection.request("POST", f"/xmlrpc/2/{service}", body, {
            "Content-Type": "text/xml", "Accept-Encoding": "identity",
        })
        response = connection.getresponse()
        if response.status in {401, 403}:
            raise RpcFailure("authorization")
        if response.status != 200 or response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise RpcFailure("rpc_unavailable")
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE or b"\x00" in data:
            raise RpcFailure("invalid_response")
        text = data.decode("utf-8")
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
            raise RpcFailure("invalid_response")
        values, method_name = xmlrpc.client.loads(text)
        if method_name is not None or len(values) != 1:
            raise RpcFailure("invalid_response")
        return values[0]
    finally:
        connection.close()


def _exchange(pipe, destination, uid, operation, argument, reference, deadline):
    try:
        if uid is None:
            uid = _request(destination, "common", "authenticate",
                           (destination.database, destination.login, destination.api_key, {}), deadline)
            if uid is False:
                raise RpcFailure("authorization")
            if type(uid) is not int or not 1 <= uid <= 2**31 - 1:
                raise RpcFailure("invalid_response")
        email = operation in {"queue_quote_email", "get_quote_email_status"}
        lookup = operation in {"get_request_status", "get_quote_email_status"}
        if operation == "get_quote_email_status":
            args = [destination.installation, *argument]
        elif email:
            args = argument
        else:
            args = [destination.installation, argument] if lookup else [argument]
        result = _request(destination, "object", "execute_kw",
                          (destination.database, uid, destination.api_key, MODEL, operation, args), deadline)
        validator = checked_email_response if email else checked_response
        outcome = (uid, validator(result, reference, lookup=lookup), None)
    except xmlrpc.client.Fault as error:
        code = ({2: "validation", 3: "authorization", 4: "authorization"}.get(error.faultCode, "rpc_unavailable")
                if type(error.faultCode) is int else "invalid_response")
        if operation in {"get_request_status", "get_quote_email_status"} and code == "validation":
            code = "invalid_response"
        outcome = (None, None, code)
    except RpcFailure as error:
        outcome = (None, None, error.code)
    except ssl.SSLCertVerificationError:
        outcome = (None, None, "tls_verification")
    except TimeoutError:
        outcome = (None, None, "rpc_timeout")
    except (OSError, http.client.HTTPException):
        outcome = (None, None, "rpc_unavailable")
    except Exception:
        outcome = (None, None, "invalid_response")
    try:
        # Only sanitized, bounded outcomes cross the pipe, including on errors.
        pipe.send(outcome)
    except OSError:
        pass  # The worker may have shut down or reached its deadline.
    finally:
        pipe.close()


def _stage_exchange(pipe, destination, uid, reference, sha256, total_size, timeout):
    try:
        while True:
            item = pipe.recv()
            if item is None:
                return
            offset, chunk_b64 = item
            if uid is None:
                uid = _request(destination, "common", "authenticate",
                               (destination.database, destination.login, destination.api_key, {}), timeout)
                if uid is False:
                    raise RpcFailure("authorization")
                if type(uid) is not int or not 1 <= uid <= 2**31 - 1:
                    raise RpcFailure("invalid_response")
            args = [destination.installation, reference, sha256, total_size, offset, chunk_b64]
            result = _request(destination, "object", "execute_kw",
                              (destination.database, uid, destination.api_key, MODEL,
                               "upload_manufacturing_chunk", args), timeout)
            validated = checked_upload_response(result, reference, total_size)
            pipe.send((uid, validated, None))
    except EOFError:
        return
    except xmlrpc.client.Fault as error:
        code = ({2: "validation", 3: "authorization", 4: "authorization"}.get(error.faultCode, "rpc_unavailable")
                if type(error.faultCode) is int else "invalid_response")
        outcome = (None, None, code)
    except RpcFailure as error:
        outcome = (None, None, error.code)
    except ssl.SSLCertVerificationError:
        outcome = (None, None, "tls_verification")
    except TimeoutError:
        outcome = (None, None, "rpc_timeout")
    except (OSError, http.client.HTTPException):
        outcome = (None, None, "rpc_unavailable")
    except Exception:
        outcome = (None, None, "invalid_response")
    try:
        pipe.send(outcome)
    except OSError:
        pass
    finally:
        pipe.close()


class OdooRPC:
    def __init__(self, destination, timeout, stop, *, store=None, lease_seconds=None):
        self.destination, self.timeout, self.stop = destination, timeout, stop
        self.store, self.lease_seconds = store, lease_seconds
        self.uid = None

    def send(self, payload):
        if "manufacturing_file_reference" in payload:
            if self.store is None:
                raise RpcFailure("invalid_source")
            staged = self._stage_file(payload)
            if staged.get("status") == "conflict":
                return staged
        return self._call("receive_request", payload, payload["request_reference"])

    def lookup(self, reference):
        return self._call("get_request_status", reference, reference)

    def _verify_local_file(self, reference, expected_sha256, expected_size):
        if (not REFERENCE.fullmatch(reference) or not SHA256.fullmatch(expected_sha256)
                or type(expected_size) is not int or not 1 <= expected_size <= MAX_STL_BYTES):
            raise RpcFailure("invalid_source")
        digest = hashlib.sha256()
        offset = 0
        while offset < expected_size:
            chunk = self._read_window(reference, expected_sha256, expected_size, offset,
                                      min(READ_WINDOW_BYTES, expected_size - offset))
            digest.update(chunk)
            offset += len(chunk)
        if digest.hexdigest() != expected_sha256:
            raise RpcFailure("invalid_source")

    def _read_window(self, reference, expected_sha256, expected_size, offset, length):
        with self.store.connect() as connection:
            row = connection.execute(
                "SELECT rowid, sha256, size_bytes FROM manufacturing_files WHERE request_id=?",
                (reference,),
            ).fetchone()
            if row is None or (row[1], row[2]) != (expected_sha256, expected_size):
                raise RpcFailure("invalid_source")
            with connection.blobopen("manufacturing_files", "contents", row[0], readonly=True) as blob:
                if len(blob) != expected_size:
                    raise RpcFailure("invalid_source")
                blob.seek(offset)
                data = blob.read(length)
        if len(data) != length:
            raise RpcFailure("invalid_source")
        return data

    def _stage_file(self, payload):
        file_ref = payload["manufacturing_file_reference"]
        original = payload["estimate"]["original_stl"]
        expected_sha256, total_size = original["sha256"], original["size_bytes"]
        if file_ref != payload["request_reference"]:
            raise RpcFailure("invalid_source")
        session_deadline = None
        if self.lease_seconds is not None:
            budget = max(self.timeout, self.lease_seconds - 2 * self.timeout - 3)
            session_deadline = time.monotonic() + budget
        self._verify_local_file(file_ref, expected_sha256, total_size)

        context = multiprocessing.get_context("spawn")
        parent_pipe, child_pipe = context.Pipe(duplex=True)
        process = context.Process(target=_stage_exchange, args=(
            child_pipe, self.destination, self.uid, file_ref, expected_sha256, total_size, self.timeout,
        ), daemon=True)
        window_start, window_bytes = 0, b""
        try:
            if self.stop.is_set():
                raise RpcFailure("shutdown")
            process.start()
            child_pipe.close()
            offset = 0
            while offset < total_size:
                if self.stop.is_set():
                    raise RpcFailure("shutdown")
                if session_deadline is not None and time.monotonic() >= session_deadline:
                    raise RpcFailure("rpc_timeout")
                chunk_len = min(CHUNK_BYTES, total_size - offset)
                if not (window_start <= offset and offset + chunk_len <= window_start + len(window_bytes)):
                    read_len = min(READ_WINDOW_BYTES, total_size - offset)
                    window_bytes = self._read_window(file_ref, expected_sha256, total_size, offset, read_len)
                    window_start = offset
                rel = offset - window_start
                chunk_b64 = base64.b64encode(window_bytes[rel:rel + chunk_len]).decode("ascii")
                deadline = time.monotonic() + self.timeout
                if session_deadline is not None:
                    deadline = min(deadline, session_deadline)
                try:
                    parent_pipe.send((offset, chunk_b64))
                except OSError:
                    raise RpcFailure("rpc_unavailable") from None
                reply = None
                while not self.stop.is_set() and (remaining := deadline - time.monotonic()) > 0:
                    if parent_pipe.poll(min(0.05, remaining)):
                        try:
                            reply = parent_pipe.recv()
                        except EOFError:
                            raise RpcFailure("rpc_unavailable") from None
                        break
                if reply is None:
                    raise RpcFailure("shutdown" if self.stop.is_set() else "rpc_timeout")
                uid, result, error = reply
                if error:
                    self.uid = None
                    raise RpcFailure(error)
                self.uid = uid
                status = result["status"]
                if status in {"complete", "already_processed", "conflict"}:
                    try:
                        parent_pipe.send(None)
                    except OSError:
                        pass
                    return result
                next_offset = result["received_bytes"]
                if next_offset <= offset or next_offset > total_size:
                    raise RpcFailure("invalid_response")
                offset = next_offset
            raise RpcFailure("invalid_response")
        finally:
            parent_pipe.close()
            child_pipe.close()
            if process.pid is not None:
                process.join(0.1)
                if process.is_alive():
                    process.kill()
                    process.join()
            process.close()

    def _call(self, operation, argument, reference):
        # The parent monotonic deadline bounds DNS, TLS and slow response bodies,
        # including authentication, even where an individual socket timeout cannot.
        context = multiprocessing.get_context("spawn")
        deadline = time.monotonic() + self.timeout
        reader, writer = context.Pipe(duplex=False)
        process = context.Process(target=_exchange, args=(
            writer, self.destination, self.uid, operation, argument, reference, self.timeout,
        ), daemon=True)
        try:
            if self.stop.is_set():
                raise RpcFailure("shutdown")
            process.start()
            writer.close()
            while not self.stop.is_set() and (remaining := deadline - time.monotonic()) > 0:
                if reader.poll(min(0.1, remaining)):
                    try:
                        uid, result, error = reader.recv()
                    except EOFError:
                        raise RpcFailure("rpc_unavailable") from None
                    if error:
                        self.uid = None
                        raise RpcFailure(error)
                    self.uid = uid
                    return result
            raise RpcFailure("shutdown" if self.stop.is_set() else "rpc_timeout")
        finally:
            reader.close()
            writer.close()
            if process.pid is not None:
                process.join(0.1)
                if process.is_alive():
                    process.kill()
                    process.join()
            process.close()


def checked_response(result, reference, *, lookup):
    if type(result) is not dict:
        raise RpcFailure("invalid_response")
    status = result.get("status")
    if ((status == "already_processed" or (status == "processed" and not lookup))
            and set(result) == {"status", "request_reference", "crm_id", "crm_type"}
            and result["request_reference"] == reference and type(result["crm_id"]) is int
            and 1 <= result["crm_id"] <= 2**31 - 1 and result["crm_type"] in ("lead", "opportunity")):
        return result
    if lookup and result == {"status": "not_found"}:
        return result
    if result == {"status": "needs_review", "code": "crm_record_unavailable"}:
        return result
    if (not lookup and status == "conflict" and set(result) == {"status", "code"}
            and type(result["code"]) is str and result["code"] in CONFLICT_CODES):
        return result
    raise RpcFailure("invalid_response")


def checked_upload_response(result, reference, total_size):
    if type(result) is not dict:
        raise RpcFailure("invalid_response")
    status = result.get("status")
    if (status in {"staging", "complete", "already_processed"}
            and set(result) == {"status", "request_reference", "received_bytes"}
            and result["request_reference"] == reference
            and type(result["received_bytes"]) is int):
        received = result["received_bytes"]
        if status == "staging" and 0 < received < total_size:
            return result
        if status in {"complete", "already_processed"} and received == total_size:
            return result
    if (status == "conflict" and set(result) == {"status", "code"}
            and type(result["code"]) is str and result["code"] in CONFLICT_CODES):
        return result
    if result == {"status": "corrupt", "code": "sha256_mismatch"}:
        raise RpcFailure("validation")
    if result == {"status": "busy", "code": "staging_capacity"}:
        raise RpcFailure("rpc_unavailable")
    raise RpcFailure("invalid_response")


def checked_email_response(result, reference, *, lookup):
    if type(result) is dict:
        status = result.get("status")
        if (status == "already_processed" or status == "processed" and not lookup):
            if (set(result) == {"status", "request_reference", "mail_state"}
                    and result["request_reference"] == reference
                    and result["mail_state"] in ("outgoing", "sent", "exception", "cancel", "received", "unknown")):
                return result
        if result == {"status": "rate_limited"}:
            raise RpcFailure("rpc_unavailable")
        if lookup and result == {"status": "not_found"}:
            return result
        if not lookup and result == {"status": "conflict", "code": "request_payload_changed"}:
            return result
    raise RpcFailure("invalid_response")
