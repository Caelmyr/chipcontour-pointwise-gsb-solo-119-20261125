"""Save immutable resin fragment photographs and source-coordinate settings."""

import json
from pathlib import Path
from threading import RLock
from uuid import uuid4

from image_lab.validation import Conflict, Invalid, identifier, integer, object_value, text

from . import bracket, contour


class Cards:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()

    def folder(self, key):
        folder = self.root / identifier(key)
        if not (folder / "card.json").is_file():
            raise Invalid("没有找到这份断片卡")
        return folder

    def read(self, key, revision=None):
        with self.lock:
            card = json.loads((self.folder(key) / "card.json").read_text())
            if revision is not None and integer(revision, "工作版本", 1) != card["revision"]:
                raise Conflict("断片卡已经改动，请重新打开")
            return card

    def settle_bracket(self, key, value):
        """Sign a carriage, or select and verify the independent return card."""
        with self.lock:
            card = self.read(key, integer(value.get("revision"), "工作版本", 1))
            stored = card.get("bracket") or {"specs": bracket.specs(None, (card["width"], card["height"])), "ticket": None}
            if value.get("action") == "sign":
                stored["specs"] = bracket.specs(value.get("specs", stored["specs"]),
                                                (card["width"], card["height"]))
                outline = contour.source_outline(contour.pixels(self.photo(key)), card["settings"])
                analysis = bracket.analyse(outline, card["settings"], stored["specs"])
                outcome = bracket.choose(analysis)
                if outcome["bracket"] is None:
                    raise Invalid(outcome["message"])
                stored["ticket"] = bracket.ticket_for(card["settings"], analysis, outcome["bracket"])
                stored["message"] = outcome["message"]
            elif value.get("action") == "return":
                ticket = stored.get("ticket")
                if not ticket:
                    raise Invalid("请先签发托架单")
                returned = self.read(identifier(value.get("card")))
                if returned["id"] == card["id"]:
                    raise Invalid("原片不能验自己，请选独立回件")
                bracket.select_return(ticket, returned)
            elif value.get("action") == "verify":
                ticket = stored.get("ticket")
                if not ticket:
                    raise Invalid("请先签发托架单")
                chosen = value.get("card")
                changed = False
                if chosen:
                    returned = self.read(identifier(chosen))
                    if returned["id"] == card["id"]:
                        raise Invalid("原片不能验自己，请选独立回件")
                    if not ticket.get("return") or ticket["return"]["card"] != returned["id"]:
                        bracket.select_return(ticket, returned, pending=False)
                        changed = True
                if not ticket.get("return"):
                    ticket["verification"] = bracket.pending_record(ticket, "缺少本次回件")
                elif not changed:
                    try:
                        returned = self.read(ticket["return"]["card"])
                    except Invalid:
                        ticket["verification"] = bracket.pending_record(ticket, "缺少本次回件")
                    else:
                        outline = contour.source_outline(contour.pixels(self.photo(returned["id"])),
                                                         returned["settings"])
                        ticket["verification"] = bracket.verify(ticket, returned, outline)
            else:
                raise Invalid("未知托架操作")
            card["bracket"] = stored
            card["revision"] = card["revision"] + 1
            self.commit(self.folder(key), card)
            return card

    @staticmethod
    def commit(folder, card):
        stage = folder / (uuid4().hex + ".tmp")
        stage.write_text(json.dumps(card, ensure_ascii=False, allow_nan=False))
        stage.replace(folder / "card.json")

    def list(self):
        with self.lock:
            rows = []
            for path in self.root.glob("*/card.json"):
                card = json.loads(path.read_text())
                rows.append({**{key: card[key] for key in ("id", "name", "synthetic", "revision")},
                             "modified_ns": path.stat().st_mtime_ns})
            return sorted(rows, key=lambda row: (-row["modified_ns"], row["id"]))

    def create(self, name, title, size, data, config, synthetic=False):
        name = text(name, "断片卡名称", 80, False)
        title = text(title, "原片名称", 140, False)
        with self.lock:
            if len(self.list()) >= 150:
                raise Invalid("断片卡库已达150份")
            key = uuid4().hex
            folder = self.root / key
            folder.mkdir()
            (folder / "capture.png").write_bytes(data)
            card = {"id": key, "revision": 1, "name": name, "photo_name": title, "synthetic": synthetic,
                    "width": size[0], "height": size[1], "settings": config,
                    "bracket": {"specs": bracket.specs(None, size), "ticket": None}}
            self.commit(folder, card)
            return card

    def demo(self):
        size, image, config = contour.practice()
        return self.create("练习 · 琥珀树脂片", "合成断片.png", size, image, config, synthetic=True)

    def update(self, key, value):
        with self.lock:
            card = self.read(key, integer(value.get("revision"), "工作版本", 1))
            incoming = object_value(value.get("settings", {}), "断片设置")
            config = contour.settings({**card["settings"], **incoming}, (card["width"], card["height"]))
            card.update(name=text(value.get("name", card["name"]), "断片卡名称", 80, False),
                        settings=config, revision=card["revision"] + 1)
            self.commit(self.folder(key), card)
            return card

    def photo(self, key):
        return self.folder(key) / "capture.png"
