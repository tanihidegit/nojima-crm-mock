#!/usr/bin/env python3
"""Deterministic synthetic 1000-customer dataset generator for customer karte UI QA.

Ownership: docs/qa/
Generates 1000 customers with relations (properties, deals, contracts, projects,
smallworks, subs, assigns, afters, inspections, todos) matching the customer_karte JSON format.
Includes intentional test edge cases:
- Same-name customers (same name, distinct CID/addr)
- Long text (corporate name, address, project name)
- Zero values (rev=0, amt=0, base=0)
- Missing values (empty strings for dates, empty addr, etc.)
- Varying project counts (0 to 5) for sorting & empty state checks.
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

ASOF = "2026-11-17"
SEED = 20261118

CITIES = ["さいたま市", "川越市", "所沢市", "越谷市", "川口市", "熊谷市", "春日部市",
          "上尾市", "草加市", "狭山市", "飯能市", "入間市"]
STAFF = ["佐藤一郎", "鈴木花子", "高橋健", "田中美咲", "伊藤誠"]

SURNAMES = ["青山", "西村", "北野", "田村", "小林", "佐藤", "鈴木", "高橋", "田中", "渡辺",
            "伊藤", "山本", "中村", "小林", "加藤", "吉田", "山田", "佐々木", "山口", "松本",
            "井上", "木村", "林", "斎藤", "清水", "山崎", "森", "池田", "橋本", "阿部"]

GIVEN = ["恒一", "保", "美和", "絵里", "健", "一郎", "花子", "美咲", "誠", "拓也",
         "直子", "和也", "洋子", "大輔", "恵", "亮", "智子", "勝", "里美", "浩二"]

CORP_A = ["みどり", "あさひ", "さくら", "ひので", "つばさ", "あおぞら", "やまぶき", "わかば",
          "ひなた", "こもれび", "ほくと", "くすのき", "はなぞの", "かわせみ", "みなみ"]
CORP_B = ["不動産", "介護", "商店", "商事", "開発", "サービス", "建設", "ホーム", "工業", "管理"]

SUB_NAMES = [
    ("V001", "〇〇電気工業(架空)", "電気"),
    ("V002", "□□設備(架空)", "給排水"),
    ("V003", "△△塗装店(架空)", "塗装"),
    ("V004", "◇◇防水工業(架空)", "防水"),
    ("V005", "☆☆サッシ硝子(架空)", "建具"),
    ("V006", "◎◎内装装飾(架空)", "内装"),
]

def generate_1000_dataset(n=1000, seed=SEED):
    rng = random.Random(seed)

    customers = []
    properties = []
    deals = []
    contracts = []
    projects = []
    smallworks = []
    afters = []
    inspections = []
    todos = []
    assigns = []

    subs = [{"id": sid, "name": sname, "trade": trade} for sid, sname, trade in SUB_NAMES]

    p_count = 0
    d_count = 0
    k_count = 0
    proj_count = 0
    s_count = 0
    af_count = 0
    i_count = 0
    t_count = 0
    a_count = 0

    # 同姓同名インデックスの予約 (例: C0010 と C0011, C0100 と C0101 を同姓同名にする)
    same_name_pairs = {10: 11, 100: 101, 500: 501}

    for i in range(1, n + 1):
        cid = f"C{i:04d}"

        # エッジケース1: 同姓同名
        if i in same_name_pairs.values():
            # ペアの親から名前をコピー
            parent_idx = [k for k, v in same_name_pairs.items() if v == i][0]
            parent_cust = customers[parent_idx - 1]
            name = parent_cust["name"]
            kubun = parent_cust["kubun"]
        elif i in same_name_pairs.keys():
            name = f"青山 恒一(架空)"
            kubun = "個人"
        elif i == 1:
            name = "青山 恒一(架空)"
            kubun = "個人"
        elif i == 2:
            name = "株式会社みどり不動産(架空)"
            kubun = "法人"
        # エッジケース2: 長文テキスト
        elif i == 20:
            name = "特定非営利活動法人 日本伝統木造建築保存再生技術研究機構付帯関東支部事務所株式会社(架空)"
            kubun = "法人"
        elif rng.random() < 0.25:
            c1 = rng.choice(CORP_A)
            c2 = rng.choice(CORP_B)
            name = f"株式会社{c1}{c2}(架空)"
            kubun = "法人"
        else:
            sur = rng.choice(SURNAMES)
            giv = rng.choice(GIVEN)
            name = f"{sur} {giv}(架空)"
            kubun = "個人"

        # ステータス決定
        # エッジケース3: ゼロ値・空状態確認用
        if i == 7 or i % 50 == 0:
            status = "見込み"
        elif i == 6 or i % 30 == 0:
            status = "小口のみ"
        elif rng.random() < 0.50:
            status = "OB"
        else:
            status = "商談中"

        sales = rng.choice(STAFF)
        # エッジケース4: 長文住所 / 欠損住所
        if i == 20:
            addr = "埼玉県さいたま市浦和区仲町四丁目三番十二号さいたま木造ハイツ参番館四階402号室(架空)"
        elif i == 25:
            addr = ""  # 欠損値
        else:
            addr = rng.choice(CITIES)

        reg_days = rng.randint(30, 700)
        reg_date = (date(2026, 11, 17) - timedelta(days=reg_days)).isoformat()
        last_date = (date(2026, 11, 17) - timedelta(days=rng.randint(1, 30))).isoformat()

        customers.append({
            "id": cid,
            "name": name,
            "kubun": kubun,
            "status": status,
            "sales": sales,
            "addr": addr,
            "last": last_date,
            "reg": reg_date
        })

        # 物件の生成（見込み以外は1〜2件）
        prop_ids = []
        if status != "見込み" or rng.random() < 0.2:
            p_count += 1
            bid = f"B{p_count:04d}"
            bname = f"{name.split('(')[0]}邸" if kubun == "個人" else f"{name.split('(')[0]} 本館"
            btype = "戸建" if kubun == "個人" else rng.choice(["RCビル", "店舗", "施設"])
            properties.append({
                "id": bid,
                "cid": cid,
                "name": bname,
                "addr": f"{addr}(架空番地)" if addr else "川越市(架空番地)",
                "type": btype
            })
            prop_ids.append(bid)

        # 商談・契約・工事
        if status in ("OB", "商談中"):
            # 商談
            d_count += 1
            did = f"D{d_count:04d}"
            phase = "受注" if status == "OB" else rng.choice(["見積", "商談", "見込"])
            amt = 0 if phase == "見込" else rng.randint(20, 500) * 100000
            due_days = rng.randint(-300, 60)
            due = (date(2026, 11, 17) + timedelta(days=due_days)).isoformat()
            deal_name = f"{name.split('(')[0]} 改修工事"
            deals.append({
                "id": did,
                "name": deal_name,
                "cid": cid,
                "phase": phase,
                "amt": amt,
                "due": due
            })

            if phase == "受注":
                k_count += 1
                kid = f"K{k_count:04d}"
                c_date = (date(2026, 11, 17) + timedelta(days=due_days + 10)).isoformat()
                base = amt if amt > 0 else 8000000
                chg = rng.choice([0, 0, 500000, -200000, 1000000])
                contracts.append({
                    "id": kid,
                    "did": did,
                    "cid": cid,
                    "date": c_date,
                    "base": base,
                    "chg": chg
                })

                # 工事 (OBなら1〜3件の工事を生成してソート確認)
                num_projs = rng.randint(1, 3) if cid in ("C0001", "C0002", "C0010") else 1
                for p_idx in range(num_projs):
                    proj_count += 1
                    pid = f"P{proj_count:04d}"
                    start_offset = -200 + p_idx * 60
                    start_d = (date(2026, 11, 17) + timedelta(days=start_offset)).isoformat()
                    # エッジケース: 施工中(引渡日未定) vs 引渡済
                    if status == "OB" and (p_idx > 0 or num_projs == 1):
                        end_d = (date(2026, 11, 17) + timedelta(days=start_offset + 45)).isoformat()
                        pstate = "完成引渡済"
                        rev = base + chg if p_idx == 0 else rng.randint(100, 500) * 10000
                    else:
                        end_d = ""  # 欠損値
                        pstate = "施工中"
                        rev = 0  # ゼロ値

                    projects.append({
                        "id": pid,
                        "name": f"{deal_name} 第{p_idx+1}工区" if num_projs > 1 else deal_name,
                        "kid": kid,
                        "bid": prop_ids[0] if prop_ids else "B0001",
                        "start": start_d,
                        "end": end_d,
                        "state": pstate,
                        "rev": rev,
                        "revdate": end_d
                    })

                    # 協力業者割り当て
                    sub = rng.choice(subs)
                    a_count += 1
                    assigns.append({
                        "id": f"A{a_count:04d}",
                        "vid": sub["id"],
                        "pid": pid,
                        "sid": "",
                        "afid": "",
                        "trade": sub["trade"],
                        "period": start_d[:7]
                    })

                    # 点検
                    if pstate == "完成引渡済":
                        i_count += 1
                        inspections.append({
                            "id": f"I{i_count:04d}",
                            "pid": pid,
                            "kind": "6ヶ月",
                            "plan": (date(2026, 11, 17) + timedelta(days=start_offset + 180)).isoformat(),
                            "done": "",
                            "result": "",
                            "state": "予定"
                        })

        # 小口工事
        if status in ("小口のみ", "OB") and rng.random() < 0.6:
            s_count += 1
            sid = f"S{s_count:04d}"
            s_amt = rng.randint(1, 10) * 10000 if status == "小口のみ" else 0  # 0円エッジケース
            s_recv = (date(2026, 11, 17) - timedelta(days=rng.randint(5, 100))).isoformat()
            smallworks.append({
                "id": sid,
                "cid": cid,
                "bid": prop_ids[0] if prop_ids else "B0001",
                "what": "蛇口水漏れ修理" if s_amt > 0 else "サッシ無料点検調整",
                "recv": s_recv,
                "done": s_recv,
                "amt": s_amt,
                "state": "完了"
            })

            sub = rng.choice(subs)
            a_count += 1
            assigns.append({
                "id": f"A{a_count:04d}",
                "vid": sub["id"],
                "pid": "",
                "sid": sid,
                "afid": "",
                "trade": sub["trade"],
                "period": s_recv[:7]
            })

        # ToDo (一部の顧客にToDoを配置)
        if rng.random() < 0.3:
            t_count += 1
            todos.append({
                "id": f"T{t_count:04d}",
                "title": f"{name.split('(')[0]} 定期フォロー",
                "rk": "顧客",
                "rid": cid,
                "who": sales,
                "due": (date(2026, 11, 17) + timedelta(days=rng.randint(-5, 15))).isoformat(),
                "state": "未着手",
                "pri": "中"
            })

    dataset = {
        "asof": ASOF,
        "customers": customers,
        "properties": properties,
        "deals": deals,
        "contracts": contracts,
        "projects": projects,
        "smallworks": smallworks,
        "subs": subs,
        "assigns": assigns,
        "afters": afters,
        "inspections": inspections,
        "todos": todos
    }
    return dataset

if __name__ == "__main__":
    out_file = Path(__file__).resolve().parent / "synthetic_1000_karte.json"
    data = generate_1000_dataset(1000)
    out_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(data['customers'])} customers to {out_file.name}")
    print(f"Properties: {len(data['properties'])}, Projects: {len(data['projects'])}, Smallworks: {len(data['smallworks'])}")
