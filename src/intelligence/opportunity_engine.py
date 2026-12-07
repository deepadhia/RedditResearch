"""Opportunity engine: runs the multi-stage filter, classifier, and deduplicator."""
import logging
from typing import Dict, Any, List, Optional
from src.storage.repository import Repository
from src.pipeline.filter_heuristic import HeuristicFilter
from src.pipeline.filter_semantic import SemanticFilter
from src.pipeline.classifier import OpportunityClassifier
from src.pipeline.deduplicator import Deduplicator

logger = logging.getLogger(__name__)

class OpportunityEngine:
    def __init__(
        self,
        repo: Optional[Repository] = None,
        heuristic: Optional[HeuristicFilter] = None,
        semantic: Optional[SemanticFilter] = None,
        classifier: Optional[OpportunityClassifier] = None,
        deduplicator: Optional[Deduplicator] = None
    ):
        self.repo = repo or Repository()
        self.heuristic = heuristic or HeuristicFilter()
        self.semantic = semantic or SemanticFilter()
        self.classifier = classifier or OpportunityClassifier()
        self.deduplicator = deduplicator or Deduplicator()

    def process_and_classify_all(self, limit: int = 20000, skip_embeddings: bool = True) -> Dict[str, Any]:
        """Runs Stage 1 -> Stage 2 -> Stage 3 -> Deduplication on unclassified raw posts."""
        raw_posts = self.repo.get_raw_posts_for_subreddits(limit=limit)
        logger.info(f"Retrieved {len(raw_posts)} raw posts for evaluation...")

        classified_opportunities: List[Dict[str, Any]] = []
        vendor_noise_count = 0
        candidate_count = 0

        # Stage 1 & Stage 2 & Stage 3
        for post in raw_posts:
            title = post["title"]
            body = post.get("body", "")
            author = post.get("author", "")

            # Stage 0: Ghost / Deleted Check
            is_ghost, _ = self.heuristic.is_ghost_or_deleted(title, body, author)
            if is_ghost:
                vendor_noise_count += 1
                opp = self.classifier.classify(post, semantic_score=0.0)
                classified_opportunities.append((post, opp))
                continue

            # Stage 1: Fast Heuristic
            is_noise, _ = self.heuristic.is_vendor_noise(title, body)
            if is_noise:
                vendor_noise_count += 1
                # Still store as Intent E with IGNORE so it is indexed and audited
                opp = self.classifier.classify(post, semantic_score=0.0)
                classified_opportunities.append((post, opp))
                continue

            # Stage 2: Semantic Similarity (skipped if skip_embeddings=True to honor rule)
            sim_score = 0.5 if skip_embeddings else self.semantic.compute_similarity(f"{title} {body}")
            candidate_count += 1

            # Stage 3: Classification
            opp = self.classifier.classify(post, semantic_score=sim_score)
            classified_opportunities.append((post, opp))

        # Stage 4: Hash-indexed Deduplication & Cross-Post Aggregation
        canonical_opportunities: Dict[str, Dict[str, Any]] = {}
        author_to_can_ids: Dict[str, List[str]] = {}
        title_prefix_to_can_ids: Dict[str, List[str]] = {}
        cross_posts_detected = 0

        for post, opp in classified_opportunities:
            author = post.get("author", "").strip().lower()
            norm_title = self.deduplicator.normalize_title(post.get("title", ""))
            words = norm_title.split()
            title_prefix = " ".join(words[:4]) if len(words) >= 4 else norm_title

            # Collect candidate canonical IDs using inverted indexes
            candidate_ids = set()
            if author and author != "[deleted]" and author in author_to_can_ids:
                candidate_ids.update(author_to_can_ids[author])
            if title_prefix and title_prefix in title_prefix_to_can_ids:
                candidate_ids.update(title_prefix_to_can_ids[title_prefix])

            is_dup = False
            for can_id in candidate_ids:
                can_data = canonical_opportunities.get(can_id)
                if can_data and self.deduplicator.are_posts_duplicate(post, can_data["post"]):
                    is_dup = True
                    cross_posts_detected += 1
                    self.repo.save_opportunity_source(
                        opp_id=can_id,
                        reddit_post_id=post["reddit_post_id"],
                        subreddit=post["subreddit"],
                        score=0.95
                    )
                    break

            if not is_dup:
                opp_id = opp["id"]
                canonical_opportunities[opp_id] = {
                    "post": post,
                    "opp": opp
                }
                if author and author != "[deleted]":
                    author_to_can_ids.setdefault(author, []).append(opp_id)
                if title_prefix:
                    title_prefix_to_can_ids.setdefault(title_prefix, []).append(opp_id)

                # Save primary canonical opportunity
                self.repo.save_opportunity(opp)
                self.repo.save_opportunity_source(
                    opp_id=opp_id,
                    reddit_post_id=post["reddit_post_id"],
                    subreddit=post["subreddit"],
                    score=1.0
                )

        logger.info(
            f"Finished processing: {len(canonical_opportunities)} canonical opportunities saved, "
            f"{cross_posts_detected} cross-posts deduplicated, {vendor_noise_count} vendor noise filtered."
        )

        return {
            "total_evaluated": len(raw_posts),
            "vendor_noise": vendor_noise_count,
            "candidates_processed": candidate_count,
            "canonical_opportunities_saved": len(canonical_opportunities),
            "cross_posts_merged": cross_posts_detected
        }
