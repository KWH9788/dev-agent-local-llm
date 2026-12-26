"""Record the generated-code runner's output from a trusted operator's tar stream."""

import json
import sys
import tarfile
from uuid import UUID

from dev_agent.engines.requirements.conversation import service as interview

FILES = {"metadata.json": 65536, "test-exit-code.txt": 16, "test.log": 1048576}


def record(metadata, exit_code, log):
    check_id = UUID(metadata["check_id"])
    generation_id = UUID(metadata["generation_id"])
    with interview.connection() as db, db.transaction():
        generation = db.execute("""SELECT * FROM code_generation WHERE id=%s AND status='completed'
            FOR KEY SHARE""", (generation_id,)).fetchone()
        if (not generation or not generation["files_sha256"]
                or metadata["project_id"] != generation["project_id"]
                or UUID(metadata["document_id"]) != generation["document_id"]
                or metadata["document_version"] != generation["document_version"]
                or metadata["sha256"] != generation["files_sha256"]
                or metadata["model"] != generation["model"]
                or metadata["requirement_ids"] != [
                    item["id"] for item in generation["document"]["content"]["requirements"]]):
            raise ValueError("Runner evidence does not match a stored code generation")
        if not 0 <= exit_code <= 255 or (exit_code == 0 and not log) or "\x00" in log:
            raise ValueError("Invalid runner exit code or log")
        db.execute("""INSERT INTO generated_check (id, generation_id, exit_code, log)
            VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING""", (check_id, generation_id, exit_code, log))
        row = db.execute("SELECT * FROM generated_check WHERE id=%s", (check_id,)).fetchone()
        if (row["generation_id"], row["exit_code"], row["log"]) != (generation_id, exit_code, log):
            raise ValueError("Runner check ID was already recorded with different evidence")
    return row


def read_bundle(stream):
    contents = {}
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            limit = FILES.get(member.name)
            if limit is None or member.name in contents or not member.isfile() or member.size > limit:
                raise ValueError("Unexpected runner evidence file")
            contents[member.name] = archive.extractfile(member).read()
    if contents.keys() != FILES.keys():
        raise ValueError("The runner metadata, exit code and log are required")
    return (json.loads(contents["metadata.json"]), int(contents["test-exit-code.txt"]),
            contents["test.log"].decode("utf-8", errors="replace").replace("\x00", "\\0"))


if __name__ == "__main__":
    try:
        row = record(*read_bundle(sys.stdin.buffer))
    except (tarfile.TarError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(str(error)) from None
    print(f'Recorded runner check {row["id"]} (exit code {row["exit_code"]})')
