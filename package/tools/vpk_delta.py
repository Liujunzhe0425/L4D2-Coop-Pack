"""Apply a compact, version-pinned copy/literal delta without external tools."""
import hashlib
import re
import struct

MAGIC = b"L4D2VPD1"
LIMIT = 96 * 1024 * 1024
HEX = re.compile(r"[a-f0-9]{64}")
ID = re.compile(r"[0-9]{1,20}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode(base, delta):
    if len(delta) < 12 or delta[:8] != MAGIC:
        raise ValueError("Invalid VPK delta header")
    target, = struct.unpack_from("<I", delta, 8)
    if not 0 < target <= LIMIT or len(base) > LIMIT or len(delta) > LIMIT:
        raise ValueError("VPK delta exceeds bounds")
    pos, out = 12, bytearray()
    while pos < len(delta):
        op = delta[pos]
        pos += 1
        if len(delta) - pos < 4:
            raise ValueError("Truncated VPK delta")
        size, = struct.unpack_from("<I", delta, pos)
        pos += 4
        if not 0 < size <= target - len(out):
            raise ValueError("Invalid VPK delta span")
        if op == 0:
            if len(delta) - pos < 4:
                raise ValueError("Truncated VPK delta copy")
            start, = struct.unpack_from("<I", delta, pos)
            pos += 4
            if start > len(base) or size > len(base) - start:
                raise ValueError("Invalid VPK delta copy range")
            out.extend(memoryview(base)[start:start + size])
        elif op == 1:
            if size > len(delta) - pos:
                raise ValueError("Truncated VPK delta literal")
            out.extend(memoryview(delta)[pos:pos + size])
            pos += size
        else:
            raise ValueError("Unknown VPK delta operation")
    if len(out) != target:
        raise ValueError("Incomplete VPK delta output")
    return out


def install(pack, ident, spec, base, target, verified_final):
    if not ID.fullmatch(ident) or set(spec) != {"member","sha256","size","prior_sha256","final_sha256"}:
        raise ValueError("Unexpected VPK delta descriptor")
    member = f"tools/vpk-deltas/{ident}.vpd"
    if spec["member"] != member or spec["final_sha256"] != verified_final:
        raise ValueError("Unpinned VPK delta")
    if not all(isinstance(spec[k], str) and HEX.fullmatch(spec[k])
               for k in ("sha256", "prior_sha256", "final_sha256")):
        raise ValueError("Invalid VPK delta SHA-256")
    source = (pack / member).resolve()
    if not source.is_relative_to(pack.resolve()):
        raise ValueError("VPK delta path escapes verified package")
    if not isinstance(spec["size"], int) or not 0 < spec["size"] <= LIMIT or source.stat().st_size != spec["size"]:
        raise ValueError("Unexpected VPK delta file size")
    if base.stat().st_size > LIMIT:
        raise ValueError("VPK delta foundation exceeds bounds")
    previous = base.read_bytes()
    delta = source.read_bytes()
    if digest(previous) != spec["prior_sha256"] or digest(delta) != spec["sha256"]:
        raise ValueError("Unexpected VPK delta source or previous-output checksum")
    final = decode(previous, delta)
    if digest(final) != verified_final:
        raise ValueError("Failed final VPK delta checksum")
    target.write_bytes(final)
