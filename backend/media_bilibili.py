"""Preserve Bilibili part labels that yt-dlp omits in flat playlist mode."""

from __future__ import annotations

from yt_dlp.extractor.bilibili import BiliBiliIE


class BiliPreviewIE(BiliBiliIE):
    """Reuse the existing page and part-list requests, not one request per part."""

    IE_NAME = BiliBiliIE.IE_NAME
    owner_name = ""
    poster = ""

    @classmethod
    def ie_key(cls):
        return BiliBiliIE.ie_key()

    def _search_json(self, *args, **kwargs):
        data = super()._search_json(*args, **kwargs)
        if isinstance(data, dict) and isinstance(data.get("videoData"), dict):
            video = data["videoData"]
            owner = video.get("owner") or data.get("upData") or {}
            self.owner_name = owner.get("name") if isinstance(owner, dict) else ""
            self.poster = video.get("pic")
        return data

    def playlist_from_matches(self, matches, playlist_id=None, playlist_title=None, *args, **kwargs):
        result = super().playlist_from_matches(matches, playlist_id, playlist_title, *args, **kwargs)
        if not isinstance(matches, list) or not all(
            isinstance(item, dict) and item.get("page") for item in matches
        ):
            return result
        details = {str(part["page"]): part for part in matches}
        entries = result["entries"]

        def enriched():
            for item in entries:
                index = item.get("url", "").rpartition("?p=")[2]
                part = details.get(index)
                if not part:
                    yield item
                    continue
                caption = str(part.get("part") or "").strip()
                label = f"{playlist_title or playlist_id} · P{index}"
                if caption and caption != playlist_title:
                    label += f" {caption}"
                yield {
                    **item,
                    "title": label,
                    "id": f"{playlist_id}_p{index}",
                    "uploader": self.owner_name,
                    "duration": part.get("duration"),
                    "thumbnail": part.get("first_frame") or self.poster,
                }

        result["entries"] = enriched()
        return result
