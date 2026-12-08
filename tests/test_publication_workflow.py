"""Guard against ambiguous Pages artifacts after GitHub Actions re-runs."""
from pathlib import Path

import yaml


def test_publication_and_retry_select_only_the_current_attempt():
    workflow = yaml.safe_load(
        (Path(__file__).parents[1] / '.github/workflows/crawl.yml').read_text()
    )
    job = workflow['jobs']['crawl-and-deploy']
    pattern = job['env']['PAGES_ARTIFACT']
    assert '${{ github.run_id }}' in pattern
    assert '${{ github.run_attempt }}' in pattern
    uploads = [s for s in job['steps'] if s.get('uses', '').startswith('actions/upload-pages-artifact@')]
    deploys = [s for s in job['steps'] if s.get('uses', '').startswith('actions/deploy-pages@')]
    assert len(uploads) == 1
    assert len(deploys) == 2
    assert uploads[0]['with']['name'] == '${{ env.PAGES_ARTIFACT }}'
    assert all(s['with']['artifact_name'] == uploads[0]['with']['name'] for s in deploys)

    # Old default artifacts and earlier attempts coexist on a re-run.
    name = lambda attempt: pattern.replace('${{ github.run_id }}', '42').replace('${{ github.run_attempt }}', str(attempt))
    artifacts = ['github-pages', 'github-pages', name(1), name(2), name(3)]
    assert artifacts.count(name(3)) == 1
    assert name(3) != name(2)
