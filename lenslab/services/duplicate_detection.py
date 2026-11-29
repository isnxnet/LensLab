from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from lenslab.library.models import Photo


class BKTree:
    """Metric index over 64-bit hashes. Radius queries avoid a full pairwise scan."""
    def __init__(self):
        self.root = None

    @staticmethod
    def distance(a: int, b: int) -> int:
        return (a ^ b).bit_count()

    def add(self, value: int, photo_id: int):
        if self.root is None:
            self.root = (value, [photo_id], {})
            return
        node = self.root
        while True:
            distance = self.distance(value, node[0])
            if distance == 0:
                node[1].append(photo_id)
                return
            if distance not in node[2]:
                node[2][distance] = (value, [photo_id], {})
                return
            node = node[2][distance]

    def query(self, value: int, radius: int) -> list[tuple[int, int]]:
        result, stack = [], [self.root] if self.root else []
        while stack:
            node = stack.pop()
            distance = self.distance(value, node[0])
            if distance <= radius:
                result.extend((photo_id, distance) for photo_id in node[1])
            stack.extend(child for edge, child in node[2].items() if distance - radius <= edge <= distance + radius)
        return result


def duplicate_groups(photos: list[Photo], threshold: int = 6, *, exact: bool = False, context=None) -> list[list[Photo]]:
    if not 0 <= threshold <= 24:
        raise ValueError("Perceptual hash threshold must be between 0 and 24 bits.")
    if exact:
        groups = defaultdict(list)
        for photo in photos:
            if context:
                context.check()
            if photo.sha256 and not photo.missing:
                groups[photo.sha256].append(photo)
        return [group for group in groups.values() if len(group) > 1]
    parent = {p.id: p.id for p in photos}
    def root(photo_id):
        while parent[photo_id] != photo_id:
            parent[photo_id] = parent[parent[photo_id]]
            photo_id = parent[photo_id]
        return photo_id
    tree = BKTree()
    for index, photo in enumerate(photos):
        if context:
            context.progress(index, len(photos), "Indexing similar photographs")
        if not photo.phash or photo.missing:
            continue
        value = int(photo.phash, 16)
        for match, _ in tree.query(value, threshold):
            parent[root(photo.id)] = root(match)
        tree.add(value, photo.id)
    groups = defaultdict(list)
    for photo in photos:
        if photo.phash and not photo.missing:
            groups[root(photo.id)].append(photo)
    return [group for group in groups.values() if len(group) > 1]


def burst_groups(photos: list[Photo], seconds: float = 3, threshold: int = 12) -> list[list[Photo]]:
    dated = []
    for photo in photos:
        try:
            dated.append((datetime.strptime(photo.metadata["captured"][:19], "%Y:%m:%d %H:%M:%S"), photo))
        except (KeyError, ValueError, TypeError):
            continue
    dated.sort(key=lambda pair: pair[0])
    groups, current, previous = [], [], None
    for timestamp, photo in dated:
        similar = bool(current and photo.phash and current[-1].phash and (int(photo.phash, 16) ^ int(current[-1].phash, 16)).bit_count() <= threshold)
        if previous is None or (timestamp - previous).total_seconds() > seconds or not similar:
            if len(current) > 1:
                groups.append(current)
            current = []
        current.append(photo)
        previous = timestamp
    if len(current) > 1:
        groups.append(current)
    return groups


def rank_group(photos: list[Photo]) -> list[Photo]:
    return sorted(photos, key=lambda p: p.quality if p.quality is not None else -1, reverse=True)
