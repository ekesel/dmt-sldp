from typing import Dict, Any, List, Optional, Callable
import requests
import logging
# AI GENERATED CODE START
from ..base import BaseConnector, SyncError
# AI GENERATED CODE END
from django.utils import timezone
# AI GENERATED CODE START
from datetime import datetime, timedelta
# AI GENERATED CODE END
from data.models import PullRequest, PullRequestReviewer, Commit
from users.resolver import UserResolver
from etl.analyzers.pr_diff import PRDiffAnalyzer

logger = logging.getLogger(__name__)

# AI GENERATED CODE START
COMMIT_HISTORY_DAYS = 180  # same window as the Azure DevOps connector
# AI GENERATED CODE END

class GitHubPRConnector(BaseConnector):
    """
    Connects to GitHub to fetch Pull Requests, Reviews, Commits, and Diffs
    calculating AI code usage percentage on the fly during sync.
    Expects config_json to have a 'repos' list of strings like ["owner/repo"].
    """
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_base = "https://api.github.com"
        if self.api_key:
            self.api_key = self.api_key.strip()

    def _get_auth_header(self) -> Dict[str, str]:
        if not self.api_key:
            return {}
        return {
            'Authorization': f'Bearer {self.api_key}',
            'Accept': 'application/vnd.github.v3+json'
        }

    def test_connection(self) -> bool:
        if not self.api_key:
            raise ValueError("GitHub Personal Access Token is required")
            
        url = f"{self.api_base}/user"
        try:
            response = requests.get(url, headers=self._get_auth_header())
            if response.status_code == 200:
                return True
            msg = f"GitHub Connection Failed: {response.status_code}"
            try:
                msg += f" - {response.json().get('message', '')}"
            except:
                pass
            raise Exception(msg)
        except Exception as e:
            logger.error(f"GitHub Connection Error: {e}")
            raise e

    def sync(self, tenant_id: int, source_id: int, progress_callback: Optional[Callable[[int, str], None]] = None) -> Dict[str, Any]:
        """
        Sync PRs, Reviews, and Commits for all configured repositories.
        """
        repos = self.config.get('repos', [])
        if not repos:
            logger.warning(f"No GitHub repos configured for source_id {source_id}")
            # AI GENERATED CODE START
            raise SyncError('no_repo')  # nothing was read, not even the token was checked
            # AI GENERATED CODE END

        headers = self._get_auth_header()
        total_repos = len(repos)
        item_count = 0

        for i, repo in enumerate(repos):
            if progress_callback:
                progress_callback(int((i/total_repos)*100), f"Syncing GitHub Repo: {repo}...")
                
            item_count += self._sync_pull_requests(repo, source_id, headers)
            self._sync_commits(repo, source_id, headers)

        # AI GENERATED CODE START
        self._finish_sync()
        # AI GENERATED CODE END
        return {'item_count': item_count}

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        if not date_str:
            return None
        try:
            clean_str = date_str.replace('Z', '+00:00')
            return datetime.fromisoformat(clean_str)
        except ValueError:
            logger.warning(f"Could not parse GitHub date: {date_str}")
            return None

    # AI GENERATED CODE START
    def _get_all_pages(self, url: str, headers: Dict, updated_since: Optional[str] = None) -> List[Dict]:
        """
        Every item of a GitHub list URL (which already has a query string), 100 per page.
        updated_since: for lists sorted by last update, newest first: stop at the page that reaches this time.
        """
        items, page = [], 1
        while True:
            resp = self._fetch(f"{url}&per_page=100&page={page}", headers=headers, ok=(409,))  # 409: empty repository
            if resp.status_code != 200:
                # Keep the pages we have; the next sync asks for the whole window again.
                logger.warning(f"Failed to fetch page {page} of {url}: {resp.status_code}")
                return items
            batch = resp.json()
            items.extend(batch)
            if len(batch) < 100 or (updated_since and batch[-1]['updated_at'] < updated_since):
                return items
            page += 1
    # AI GENERATED CODE END

    def _sync_commits(self, repo: str, source_id: int, headers: Dict):
        """
        Fetch commits for a specific repository.
        """
        # AI GENERATED CODE START
        since = (timezone.now() - timedelta(days=COMMIT_HISTORY_DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ')
        for c in self._get_all_pages(f"{self.api_base}/repos/{repo}/commits?since={since}", headers):
            sha = c.get('sha')
            commit_data = c.get('commit', {})
            author_data = commit_data.get('author') or {}

            # Empty, not null: one commit without an author must not stop the sync.
            email = self.identity_resolver.resolve(author_data.get('email')) or ''
            name = author_data.get('name') or ''
            # AI GENERATED CODE END
            message = commit_data.get('message', '')
            date_str = author_data.get('date')
            
            committed_at = self._parse_date(date_str) or timezone.now()
            resolved_author = UserResolver.resolve_by_identity('github', email)
            
            # GitHub list endpoint doesn't give additions/deletions easily without single commit fetch
            # We skip detailed fetch to save rate limits
            
            Commit.objects.update_or_create(
                external_id=sha,
                source_config_id=source_id,
                defaults={
                    'repository_name': repo,
                    'author_email': email,
                    'author_name': name,
                    'resolved_author': resolved_author,
                    'message': message[:2000],
                    'committed_at': committed_at,
                    'additions': 0,
                    'deletions': 0
                }
            )

    def _sync_pull_requests(self, repo: str, source_id: int, headers: Dict) -> int:
        """
        Fetch PRs, Diffs, and Reviews for a repository.
        """
        # AI GENERATED CODE START
        # Every PR (open and closed) updated in the window; the pulls API has no `since`, so stop by date.
        # ponytail: 2-3 API calls per PR on every sync (GitHub allows 5000 an hour). If big repos hit that,
        # skip PRs whose updated_at has not changed.
        since = (timezone.now() - timedelta(days=COMMIT_HISTORY_DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ')
        prs = self._get_all_pages(
            f"{self.api_base}/repos/{repo}/pulls?state=all&sort=updated&direction=desc", headers, updated_since=since)
        # AI GENERATED CODE END
        count = 0
        
        for pr in prs:
            pr_id = str(pr.get('number'))
            title = pr.get('title', '')
            state = pr.get('state') # open, closed
            
            is_merged = pr.get('merged_at') is not None
            pr_status = 'completed' if is_merged else ('abandoned' if state == 'closed' else 'active')
            
            # AI GENERATED CODE START
            # GitHub often hides emails, login is fallback. A deleted account has no user: empty, not null.
            email = self.identity_resolver.resolve((pr.get('user') or {}).get('login')) or ''
            # AI GENERATED CODE END
            resolved_author = UserResolver.resolve_by_identity('github', email)
            
            created_at = self._parse_date(pr.get('created_at')) or timezone.now()
            updated_at = self._parse_date(pr.get('updated_at')) or created_at
            merged_at = self._parse_date(pr.get('merged_at'))
            
            source_ref = pr.get('head', {}).get('ref', '')
            target_ref = pr.get('base', {}).get('ref', '')
            pr_url = pr.get('html_url', '')
            
            # Skip diff fetch if already analyzed — only run for new/unanalyzed PRs
            # AI GENERATED CODE START
            # PR numbers repeat across repos: without the repo, PR 7 of one took the AI % of PR 7 of another.
            existing_pr = PullRequest.objects.filter(
                external_id=pr_id, source_config_id=source_id, repository_name=repo).first()
            # AI GENERATED CODE END
            if existing_pr and existing_pr.ai_code_percent is not None:
                ai_data = {
                    'ai_lines': existing_pr.ai_generated_lines,
                    'total_lines': existing_pr.total_changed_lines,
                    'percent': existing_pr.ai_code_percent,
                }
            else:
                diff_url = pr.get('url')
                ai_data = {'ai_lines': 0, 'total_lines': 0, 'percent': 0.0}
                if diff_url:
                    diff_headers = {**headers, 'Accept': 'application/vnd.github.v3.diff'}
                    # AI GENERATED CODE START
                    try:
                        # GitHub refuses very big diffs (406, sometimes 5xx): normal, those stay at 0%.
                        diff_resp = self._fetch(diff_url, headers=diff_headers, ok=(404, 406, 500, 502, 503))
                        if diff_resp.status_code == 200:
                            ai_data = PRDiffAnalyzer.calculate_ai_usage(diff_resp.text)
                    except requests.RequestException:  # noted by _fetch; no AI % saved, so the next sync tries again
                        ai_data = {'ai_lines': None, 'total_lines': None, 'percent': None}
                    # AI GENERATED CODE END

            pr_obj, created = PullRequest.objects.update_or_create(
                external_id=pr_id,
                source_config_id=source_id,
                repository_name=repo,
                defaults={
                    'title': title,
                    'author_email': email,
                    'resolved_author': resolved_author,
                    'status': pr_status,
                    'source_branch': source_ref,
                    'target_branch': target_ref,
                    'created_at': created_at,
                    'updated_at': updated_at,
                    'merged_at': merged_at,
                    'pr_url': pr_url,
                    'ai_code_percent': ai_data['percent'],
                    'ai_generated_lines': ai_data['ai_lines'],
                    'total_changed_lines': ai_data['total_lines'],
                    'diff_analyzed_at': timezone.now(),
                }
            )
            
            # Sync Reviews & Commits
            self._sync_pr_reviews(repo, pr_id, pr_obj, headers)
            self._sync_pr_commits(repo, pr_id, source_id, headers)
            count += 1
            
        return count

    def _sync_pr_commits(self, repo: str, pr_number: str, source_id: int, headers: Dict):
        """
        Fetch commits for a specific PR and store them in the Commit model.
        """
        # AI GENERATED CODE START
        commits = self._get_all_pages(f"{self.api_base}/repos/{repo}/pulls/{pr_number}/commits?", headers)
        if commits:
            # AI GENERATED CODE END
            for c in commits:
                sha = c.get('sha')
                if not sha: continue
                commit_data = c.get('commit', {})
                author_data = commit_data.get('author', {})
                github_author = c.get('author') or {}
                
                raw_email = author_data.get('email') or github_author.get('login') or ''
                email = self.identity_resolver.resolve(raw_email)
                name = author_data.get('name') or github_author.get('login') or ''
                message = commit_data.get('message', '')
                date_str = author_data.get('date')
                
                committed_at = self._parse_date(date_str) or timezone.now()
                resolved_author = UserResolver.resolve_by_identity('github', email)
                
                Commit.objects.update_or_create(
                    external_id=sha,
                    source_config_id=source_id,
                    defaults={
                        'repository_name': repo,
                        'author_email': email,
                        'author_name': name,
                        'resolved_author': resolved_author,
                        'message': message[:2000],
                        'committed_at': committed_at,
                        'additions': 0,
                        'deletions': 0
                    }
                )

    def _sync_pr_reviews(self, repo: str, pr_number: str, pr_obj: PullRequest, headers: Dict):
        """
        Fetch reviews for a specific PR.
        """
        # AI GENERATED CODE START
        url = f"{self.api_base}/repos/{repo}/pulls/{pr_number}/reviews?per_page=100"
        # AI GENERATED CODE END
        # AI GENERATED CODE START
        resp = self._fetch(url, headers=headers)
        # AI GENERATED CODE END
        
        if resp.status_code == 200:
            # AI GENERATED CODE START
            # GitHub sends every review, oldest first, but we store one per reviewer: the latest real one
            # (approved / changes requested / dismissed). A comment is kept only if there is nothing else,
            # else a comment after an approval turned the vote to 0 and the review was not counted.
            by_reviewer = {}
            for review in resp.json():
                rev_email = self.identity_resolver.resolve((review.get('user') or {}).get('login'))  # Fallback to login
                if not rev_email or review.get('state') == 'PENDING':  # PENDING = draft, not submitted yet
                    continue
                kept = by_reviewer.get(rev_email)
                if kept and review.get('state') == 'COMMENTED' and kept.get('state') != 'COMMENTED':
                    continue
                by_reviewer[rev_email] = review

            for rev_email, review in by_reviewer.items():
                user = review['user']
                # AI GENERATED CODE END
                rev_name = user.get('login', '')
                state = review.get('state', '')
                
                # Normalize vote
                vote = 10 if state == 'APPROVED' else (0 if state == 'COMMENTED' else 5)
                reviewed_at = self._parse_date(review.get('submitted_at'))
                
                resolved_rev = UserResolver.resolve_by_identity('github', rev_email)
                
                PullRequestReviewer.objects.update_or_create(
                    pull_request=pr_obj,
                    reviewer_email=rev_email,
                    defaults={
                        'reviewer_name': rev_name,
                        'resolved_reviewer': resolved_rev,
                        'vote': vote,
                        'reviewed_at': reviewed_at
                    }
                )
