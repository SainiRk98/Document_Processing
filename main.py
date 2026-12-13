
"""Run the document extraction pipeline: python main.py"""

import hashlib
import json
import logging
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from extractors import SUPPORTED, extract


# Project root directory
BASE = Path(__file__).resolve().parent


# Calculate SHA256 hash of a file
def sha256(path):
    digest = hashlib.sha256()

    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)

    return digest.hexdigest()


# Configure pipeline logger
def logger_for(log_dir, filename):
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(str(log_dir / filename))
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.FileHandler(
            log_dir / filename,
            encoding='utf-8'
        )

        handler.setFormatter(
            logging.Formatter(
                '%(asctime)s | %(levelname)s | %(message)s'
            )
        )

        logger.addHandler(handler)

    return logger


# Safely write output using a temporary file
def atomic_write(path, data):
    temp = path.with_name(
        path.name + '.' + uuid4().hex + '.tmp'
    )

    try:
        temp.write_bytes(data)
        os.replace(temp, path)

    finally:
        temp.unlink(missing_ok=True)


# Main pipeline execution
def main():

    input_dir = BASE / "input"
    output_dir = BASE / "output"
    log_dir = BASE / "logs"

    # Initialize logger
    logger = logger_for(log_dir, "pipeline.log")

    # Initialize manifest
    manifest = {
        "total_files": 0,
        "success": 0,
        "review": 0,
        "failed": 0,
        "files": []
    }

    output_dir.mkdir(parents=True, exist_ok=True)

    # Find all supported input files
    input_files = sorted(
        path for path in input_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() in SUPPORTED
    )

    print(f"Found {len(input_files)} supported files.")

    # Process each file
    for source in input_files:

        start_time = perf_counter()

        try:
            # Calculate original file hash
            source_hash = sha256(source)

            # Extract file content
            data, metadata, warnings = extract(source)

            # Generate output filename
            output_path = output_dir / f"{source.stem}.txt"

            # Save extracted content
            atomic_write(output_path, data)

            # Verify source file has not changed
            if sha256(source) != source_hash:
                raise RuntimeError(
                    "Source file changed during extraction"
                )

            # Calculate output hash
            output_hash = sha256(output_path)

            # Determine processing status
            status = "REVIEW" if warnings else "SUCCESS"

            # Create file record
            record = {
                "source": str(source.relative_to(BASE)),
                "output": str(output_path.relative_to(BASE)),
                "source_sha256": source_hash,
                "output_sha256": output_hash,
                "metadata": metadata,
                "warnings": warnings,
                "status": status,
                "duration_seconds": round(
                    perf_counter() - start_time, 3
                )
            }

            manifest["files"].append(record)
            manifest[status.lower()] += 1

            logger.info(
                "%s | %s | %s",
                status,
                source.name,
                warnings
            )

            print(f"{status}: {source.name}")

        except Exception as error:

            manifest["failed"] += 1

            record = {
                "source": str(source.relative_to(BASE)),
                "status": "FAILED",
                "error": str(error),
                "duration_seconds": round(
                    perf_counter() - start_time, 3
                )
            }

            manifest["files"].append(record)

            logger.exception("FAILED: %s", source.name)

            print(f"FAILED: {source.name} - {error}")

    # Update total file count
    manifest["total_files"] = len(input_files)

    # Save JSON manifest
    manifest_path = log_dir / "manifest.json"

    log_dir.mkdir(parents=True, exist_ok=True)

    atomic_write(
        manifest_path,
        json.dumps(
            manifest,
            indent=4,
            ensure_ascii=False
        ).encode("utf-8")
    )

    # Print pipeline summary
    print("\n========== PIPELINE SUMMARY ==========")
    print(f"Total files : {manifest['total_files']}")
    print(f"Success     : {manifest['success']}")
    print(f"Review      : {manifest['review']}")
    print(f"Failed      : {manifest['failed']}")
    print("======================================")


if __name__ == "__main__":
    main()
