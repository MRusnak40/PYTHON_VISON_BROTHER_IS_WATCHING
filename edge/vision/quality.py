# VÝBĚR POUŽITELNÝCH FOTEK OBLIČEJE.
# Jednoduchá pravidla hodnotí velikost, ostrost, jas a rozmanitost vzorků.
# Skóre není kalibrované měření ani pravděpodobnost správné identity.

"""Jednoduchá pravidla kvality výřezu; prahy nejsou kalibrovaný model."""

import cv2
import numpy as np


def lighting_condition(quality):
    """Hrubá skupina podmínek pro rozmanitost galerie, nikoli měření osvětlení."""
    brightness = quality.get("face_brightness", quality.get("brightness"))
    return ("unknown" if brightness is None else "dark" if brightness < 70
            else "bright" if brightness > 170 else "normal")


def recognition_weight(quality):
    """Slabší expozice má nižší váhu; nezvyšuje toleranci embeddingového matchingu."""
    return quality["score"] * (1.0 if quality.get("well_exposed", True) else 0.6)


def quality_description(quality):
    """Konkrétní důvod čekání; nepovažuje nízké skóre automaticky za špatné světlo."""
    if quality.get("rejection_reason"):
        return quality["rejection_reason"]
    if not quality.get("well_exposed", True) and quality.get("exposure_reason"):
        return quality["exposure_reason"]
    if quality.get("contrast", 255) < 25:
        return "nizky kontrast / malo detailu tvare"
    if quality.get("sharpness", 400) < 240:
        return f"mene detailu / ostrost {quality['sharpness']:.0f}"
    if min(quality.get("width", 224), quality.get("height", 224)) < 160:
        return f"maly detail tvare ({quality['width']}x{quality['height']} px)"
    condition = lighting_condition(quality)
    if condition in ("dark", "bright"):
        return "tmavsi tvar" if condition == "dark" else "svetlejsi tvar"
    return f"cekam na lepsi detail (q {quality['score']:.2f})"


# Vrátí slovník s kvalitou výřezu, použitelností, otiskem fotky a odhadem pohledu.
def evaluate_face(crop, confidence, keypoints):
    """BGR výřez + confidence detektoru + body tváře → jeden slovník metadat kvality.

    score = heuristická kvalita 0–1, usable = splnění všech prahů,
    width/height = původní pixely, sharpness = rozptyl Laplaciánu,
    confidence = výstup MTCNN, view = hrubý pohled, fingerprint = dHash fotografie.
    """
    # Převedeme typ NumPy na běžný Python float, který lze zapsat do JSON.
    confidence = float(confidence)
    height, width = crop.shape[:2]  # Původní výška a šířka výřezu v pixelech.
    # Pro ostrost a jas nepotřebujeme barvy, použijeme odstíny šedi.
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)  # Jednokanálový obraz jasu.
    # Ostrost porovnáme při stejném rozměru, aby větší výřez automaticky nevyhrál.
    normalized = cv2.resize(gray, (112, 112), interpolation=cv2.INTER_AREA)
    # Laplacián zvýrazní změny jasu; rozptyl jeho hodnot zde slouží jako ukazatel ostrosti.
    sharpness = float(cv2.Laplacian(normalized, cv2.CV_64F).var())
    brightness = float(gray.mean())  # Průměrný jas původního výřezu, 0 až 255.
    # Extrémně tmavý/světlý střed výřezu neslouží k automatickému založení osoby.
    # Ořez omezuje vliv vlasů a pozadí. Nejde o detektor zakrytí.
    center = gray[height // 5:4 * height // 5, width // 5:4 * width // 5]
    if not center.size:
        center = gray
    face_brightness = float(np.median(center))
    contrast = float(np.percentile(center, 90) - np.percentile(center, 10))
    well_exposed = bool((center <= 15).mean() < 0.20 and (center >= 240).mean() < 0.20)
    # Vážené skóre kombinuje velikost (35 %), ostrost (50 %) a výstup detektoru (15 %).
    # min(..., 1.0) zastropuje příspěvek každé vlastnosti.
    components = {"size": 0.35 * min(min(width, height) / 224, 1.0),
                  "detail": 0.50 * min(sharpness / 400, 1.0),
                  "detection": 0.15 * confidence}
    score = sum(components.values())
    # Musí současně platit všechny podmínky, samotné celkové skóre nestačí.
    reason = None
    if min(width, height) < 80:
        reason = f"maly oblicej ({width}x{height} px; min. 80)"
    elif confidence < 0.95:
        reason = "slaba detekce obliceje"
    elif sharpness < 60:
        reason = f"slabe detaily / kontrast (ostrost {sharpness:.0f}; min. 60)"
    elif not 30 <= brightness <= 225:
        reason = "tmavy / presvetleny oblicej"
    elif score < 0.50:
        reason = f"malo detailu ({width}x{height} px; ostrost {sharpness:.0f}; q {score:.2f})"
    usable = reason is None

    geometry = face_geometry(keypoints)
    return {
        "score": round(score, 4), "usable": usable,
        "score_components": {name: round(value, 4) for name, value in components.items()},
        "width": width, "height": height,
        "sharpness": round(sharpness, 2), "confidence": float(confidence),
        "well_exposed": well_exposed, "crop_well_exposed": well_exposed,
        "brightness": round(brightness, 2), "rejection_reason": reason,
        "face_brightness": round(face_brightness, 2), "contrast": round(contrast, 2),
        **geometry, "fingerprint": image_fingerprint(gray),
    }


def face_geometry(keypoints):
    """Poměry pěti bodů pro rozmanitost vzorků, nikoli další nezávislá identita."""
    geometry = {"view": "unknown"}
    view = "unknown"  # Bez dostatečně vzdálených bodů očí nelze pohled odhadnout.
    if all(name in keypoints for name in ("left_eye", "right_eye", "nose")):
        eye_a, eye_b = keypoints["left_eye"], keypoints["right_eye"]  # Body (x, y) obou očí.
        eye_vector = np.asarray(eye_b, dtype=float) - eye_a
        if eye_vector[0] < 0:
            eye_vector = -eye_vector
        eye_span = float(np.linalg.norm(eye_vector))
        if eye_span > 1:
            horizontal = eye_vector / eye_span
            vertical = np.asarray([-horizontal[1], horizontal[0]])
            eye_center = (np.asarray(eye_a) + eye_b) / 2
            nose = np.asarray(keypoints["nose"]) - eye_center
            offset = float(np.dot(nose, horizontal) / eye_span)
            geometry["yaw_offset"] = round(offset, 4)
            view = "left" if offset < -0.15 else "right" if offset > 0.15 else "front"
            if all(name in keypoints for name in ("mouth_left", "mouth_right")):
                mouth = (np.asarray(keypoints["mouth_left"]) + keypoints["mouth_right"]) / 2 - eye_center
                mouth_width = np.linalg.norm(np.asarray(keypoints["mouth_left"]) - keypoints["mouth_right"])
                geometry["mouth_width_ratio"] = round(float(mouth_width / eye_span), 4)
                face_height = float(np.dot(mouth, vertical))
                # Při pohledu shora se projekce nosu přibližuje k ústům.
                # Rozlišíme jen čitelný pohled s oběma očima a ústy, ne temeno hlavy.
                if face_height > eye_span * 0.25:
                    ratio = float(np.dot(nose, vertical) / face_height)
                    geometry["vertical_ratio"] = round(ratio, 4)
                    if 0.68 <= ratio <= 0.95 and abs(offset) <= 0.25:
                        view = "above"
    geometry["view"] = view
    return geometry


def estimate_view(keypoints) -> str:
    """Zpětně kompatibilní dotaz na hrubý pohled, nikoli měřený úhel."""
    return face_geometry(keypoints)["view"]


def feature_exposure(crop, keypoints):
    """Expozice kolem očí/nosu/úst; světlé čelo či pozadí samy nerozhodují."""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    names = ("left_eye", "right_eye", "nose", "mouth_left", "mouth_right")
    eye_span = np.linalg.norm(np.asarray(keypoints["left_eye"]) - keypoints["right_eye"])
    radius = max(3, round(float(eye_span) * 0.16))
    regions = {}
    for name in names:
        x, y = map(round, keypoints[name])
        patch = gray[max(0, y - radius):min(gray.shape[0], y + radius + 1),
                     max(0, x - radius):min(gray.shape[1], x + radius + 1)]
        regions[name] = {"dark": round(float((patch <= 15).mean()), 4) if patch.size else 1.0,
                         "bright": round(float((patch >= 240).mean()), 4) if patch.size else 1.0,
                         "contrast": round(float(np.percentile(patch, 90) - np.percentile(patch, 10)), 2)
                         if patch.size else 0.0}
    # Pro učení zůstává přísný limit. Při mírně horším světle lze jen rozpoznávat,
    # pokud má každá dotčená oblast stále kontrast a není převážně ztracená.
    exposure_usable = all(max(region["dark"], region["bright"]) < 0.20
                          or (max(region["dark"], region["bright"]) < 0.50 and region["contrast"] >= 25)
                          for region in regions.values())
    issue = next(((name, region) for name, region in regions.items()
                  if max(region["dark"], region["bright"]) >= 0.20), None)
    names_cs = {"left_eye": "leveho oka", "right_eye": "praveho oka", "nose": "nosu",
                "mouth_left": "ust", "mouth_right": "ust"}
    reason = None
    if issue is not None:
        name, region = issue
        reason = f"{'tmava' if region['dark'] >= region['bright'] else 'prepalena'} oblast {names_cs[name]}"
    return {"well_exposed": issue is None, "exposure_usable": exposure_usable,
            "exposure_regions": regions, "exposure_reason": reason}


def image_fingerprint(gray) -> str:
    """Šedý výřez → 16 hex znaků dHash; podobnost fotografií, nikoli identita osoby."""
    # Z malého obrazu vytvoříme 64bitový otisk porovnáním sousedních pixelů.
    # Hledá podobné fotky; není to embedding pro rozpoznávání člověka.
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)  # 8 řádků po 9 pixelech.
    fingerprint = 0  # Celé číslo, do kterého postupně přidáme 64 porovnání.
    # DŮLEŽITÁ SMYČKA: 8 × 8 porovnání sousedů → 64 bitů otisku.
    for bit in (small[:, 1:] > small[:, :-1]).flat:
        # Každé porovnání přidá jeden bit; výsledek uložíme jako 16 šestnáctkových znaků.
        fingerprint = (fingerprint << 1) | int(bit)
    return f"{fingerprint:016x}"
