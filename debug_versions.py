import sys, os
sys.path.insert(0, '.')
from app.services.version_manifest_service import VersionManifestService
from app.services.version_details_service import VersionDetailsService, ManifestServiceError

manifest_svc = VersionManifestService()
details_svc = VersionDetailsService()

# First fetch the manifest
manifest = manifest_svc.fetch_manifest()
versions = manifest_svc.get_versions()

# Try a bunch of versions
test_ids = ['1.21.1', '1.21', '1.20.5', '1.19.4', '1.18.2', '1.16.5', '1.12.2', '1.10.2', '1.7.10']

for vid in test_ids:
    try:
        vi = manifest_svc.find_version(vid)
        if vi is None:
            print(f'{vid}: NOT IN MANIFEST')
            continue
        try:
            vd = details_svc.get_version_details(vid)
            # Check if all required fields are present
            has_args = vd.minecraftArguments is not None and isinstance(vd.minecraftArguments, str) and len(vd.minecraftArguments) > 0
            print(f'{vid}: OK - mainClass={vd.mainClass}, minecraftArgsLen={len(vd.minecraftArguments) if vd.minecraftArguments else 0}, hasArgs={has_args}')
        except ManifestServiceError as e:
            print(f'{vid}: ManifestServiceError: {str(e)[:80]}')
        except Exception as e:
            print(f'{vid}: Exception: {type(e).__name__}: {str(e)[:80]}')
    except Exception as e:
        print(f'{vid}: Error finding: {type(e).__name__}: {str(e)[:40]}')