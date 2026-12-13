"""Verify run coverage, hashes and extracted content: python validate.py"""
import json
from pathlib import Path

from extractors import SUPPORTED, extract
from main import BASE, logger_for, sha256


def validate(input_dir, output_dir, log_dir):
    input_dir, output_dir, log_dir = map(Path, (input_dir, output_dir, log_dir))
    logger = logger_for(log_dir, 'validation.log')
    manifest = json.loads((log_dir / 'manifest.json').read_text(encoding='utf-8'))
    records = manifest['files']
    current = {p.name for p in input_dir.iterdir() if p.is_file()
               and not p.name.startswith(('.', '~$')) and p.suffix.lower() in SUPPORTED}
    results = []
    if not records or current != {r['source'] for r in records}:
        results.append(('FAIL', 'Input coverage: missing/new inputs or empty batch'))
    for record in records:
        name = record['source']
        try:
            if record['status'] == 'FAILED':
                raise ValueError('Extraction failed; see pipeline.log')
            source = input_dir / name
            output = output_dir / record['output']
            if sha256(source) != record['source_sha256']:
                raise ValueError('Source hash changed')
            if sha256(output) != record['output_sha256']:
                raise ValueError('Output hash changed')
            expected, details, warnings = extract(source)
            if output.read_bytes() != expected:
                raise ValueError('Output differs from extracted source content')
            if details != record['details'] or warnings != record['warnings']:
                raise ValueError('Extraction metadata/warnings changed')
            if source.suffix.lower() == '.txt' and source.read_bytes() != output.read_bytes():
                raise ValueError('TXT bytes changed')
            status = 'REVIEW' if warnings or record['status'] == 'REVIEW' else 'PASS'
            results.append((status, name))
        except Exception as exc:
            results.append(('FAIL', f'{name}: {exc}'))
    for status, message in results:
        print(f'{status} | {message}')
        logger.info('%s | %s | %s', manifest['run_id'], status, message)
    print('NOTE: Automated comparison checks reproducibility and integrity, not complete PDF visual fidelity.')
    return results


if __name__ == '__main__':
    results = validate(BASE / 'input', BASE / 'output', BASE / 'logs')
    raise SystemExit(1 if any(s == 'FAIL' for s, _ in results)
                     else 2 if any(s == 'REVIEW' for s, _ in results) else 0)