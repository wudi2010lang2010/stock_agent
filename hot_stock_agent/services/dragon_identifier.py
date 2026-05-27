from __future__ import annotations


class DragonIdentifier:
    def identify(self, snapshots: list[dict]) -> list[dict]:
        if not snapshots:
            return []

        sector_groups: dict[str, list[dict]] = {}
        for s in snapshots:
            sec = s.get("sector") or ""
            if sec:
                sector_groups.setdefault(sec, []).append(s)

        result = []
        for s in snapshots:
            layer = s.get("layer", "")
            bucket = s.get("candidate_bucket", "")
            total = s.get("total_score") or 0
            first = s.get("first_score") or 0
            sector = s.get("sector") or ""

            dragon_type = "暂无"
            confidence = 0
            reasons = []
            verify = []

            # 情绪龙头: A + core_1_3 + first >= 60
            if layer == "A" and bucket == "core_1_3" and first >= 60:
                dragon_type = "情绪龙头"
                confidence = 75
                reasons = [
                    "A层涨停/连板来源",
                    f"核心Top1-3交易层",
                    f"所属{sector}板块" if sector else "",
                    f"初排粗排评分 {first:.1f}",
                ]
                verify = [
                    "板块继续流入",
                    "个股不炸板",
                    "分时不跌破均价",
                ]
            # 容量龙头: B + backup_4_10 or core_1_3 + total_score 同板块最高 (必须有板块)
            elif layer == "B" and bucket in ("backup_4_10", "core_1_3") and sector:
                peers = sector_groups.get(sector, [s])
                max_total = max(p.get("total_score") or 0 for p in peers)
                if total >= max_total:
                    dragon_type = "容量龙头"
                    confidence = 60
                    reasons = [
                        "B层热榜来源",
                        f"所属{sector}板块成交额最大",
                        f"综合评分 {total:.1f}",
                    ]
                    verify = [
                        "板块资金继续流入",
                        "个股放量企稳",
                        "不缩量回落",
                    ]
                else:
                    dragon_type = "趋势龙头"
                    confidence = 45
                    reasons = [f"B层热榜来源，综合评分 {total:.1f}"]
                    verify = ["板块趋势延续", "个股量能持续"]
            # 趋势龙头: total >= 70 or trend
            elif total >= 70:
                dragon_type = "趋势龙头"
                confidence = 50
                reasons = [
                    f"综合评分 {total:.1f}，趋势强势",
                    f"{layer}层来源" if layer else "",
                ]
                verify = ["趋势不破", "量能跟随"]
            # 补涨龙头: backup_4_10 + same sector has core_1_3 leader
            elif bucket == "backup_4_10" and sector:
                peers = sector_groups.get(sector, [])
                has_core = any(p.get("candidate_bucket") == "core_1_3" for p in peers if p is not s)
                if has_core:
                    dragon_type = "补涨龙头"
                    confidence = 55
                    reasons = [
                        f"{sector}板块存在核心龙头",
                        "备选晋级候选",
                    ]
                    verify = ["板块龙头继续强", "补涨标的放量跟随"]

            if dragon_type == "暂无":
                confidence = 0
                reasons = ["无明显龙头特征"]

            result.append({
                **s,
                "dragon_type": dragon_type,
                "dragon_confidence": confidence,
                "dragon_reason": "\n".join(r for r in reasons if r),
                "dragon_verify": "\n".join(verify) if verify else "",
            })

        return result
