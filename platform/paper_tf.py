"""Opt-in, local reading of a ruled T/F table. No key is available to the reader.

The instructor specifies a fixed page and a two-row grid with one numbered
header per column. Abstain on missing geometry, conflicting strokes or blanks.
"""
from __future__ import annotations

import math

import paper_pdf as pdf


def _runs(mask):
    import numpy as np
    indices = np.flatnonzero(mask)
    if not len(indices):
        return []
    return [(int(g[0]), int(g[-1])) for g in np.split(indices, np.flatnonzero(np.diff(indices)>1)+1)]


def _grid(gray, count):
    """Require a unique ruled pair of rows, all dividers and a populated header."""
    import cv2
    import numpy as np
    h, w = gray.shape
    if not 4 <= count <= 20 or w < 600 or h < 600:
        return None
    mask = (gray < 155).astype("uint8")
    # Deskew only from long, nearly horizontal rules.
    lines = cv2.HoughLinesP(mask*255, 1, np.pi/720, threshold=round(w*.24),
                            minLineLength=w*.34, maxLineGap=w*.02)
    if lines is None:
        return None
    angles = [math.degrees(math.atan2(y2-y1, x2-x1))
              for x1,y1,x2,y2 in lines[:,0] if abs(y2-y1) < .075*(x2-x1)]
    if len(angles) < 3:
        return None
    angle = float(np.median(angles))
    transform = cv2.getRotationMatrix2D((w/2,h/2), angle, 1)
    if abs(angle) > .08:
        gray = cv2.warpAffine(gray, transform, (w,h), borderValue=255)
        mask = (gray < 155).astype("uint8")
    else:
        transform = cv2.getRotationMatrix2D((w/2,h/2), 0, 1)
    # Deskewed rules can break at pen crossings. Close small holes only in
    # this geometry mask. Never paint the corresponding pixels into a letter.
    rules = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, 2*(w//320)+1), "uint8"))
    bars = cv2.morphologyEx(rules, cv2.MORPH_OPEN, np.ones((1, max(w//20,12)), "uint8"))
    bands = _runs(bars.sum(axis=1) > .36*w)
    candidates = []
    for top, middle, bottom in zip(bands, bands[1:], bands[2:]):
        if bottom[1] > .5*h:
            continue
        height = middle[0] - top[0]
        if not (18 <= height <= h*.115 and .84*height <= bottom[0]-middle[0] <= height*1.16):
            continue
        if max(b-a for a,b in (top,middle,bottom)) > .23*height:
            continue
        # Thin vertical strokes in the letters must not count as column rules.
        band = mask[top[0]:bottom[1]+1]
        vertical = cv2.morphologyEx(band, cv2.MORPH_OPEN, np.ones((max(8,height//3),1),"uint8"))
        edges = _runs(vertical.mean(axis=0) > .78)
        if len(edges) == count+2:
            # A printed digit touching a long pen stroke can look like a
            # divider. A true divider has to meet the top of the header.
            first = top[1]-top[0]+1
            junction = band[first:first+max(3,round(.10*height))]
            edges = [(a,b) for a,b in edges if junction[:,a:b+1].any(axis=1).mean() >= .65]
        if len(edges) != count+1:
            continue
        widths = np.diff([(a+b)/2 for a,b in edges])
        pitch = float(np.median(widths))
        if (min(widths) < max(22,pitch*.85) or max(widths) > pitch*1.15 or
                not .23*pitch < height < 1.18*pitch or
                max(b-a for a,b in edges) > .16*pitch):
            continue
        for left,right in zip(edges,edges[1:]):
            header = mask[top[1]+2:middle[0]-1, left[1]+2:right[0]-1]
            if not header.size or not .01 < header.mean() < .45:
                break
        else:
            candidates.append((edges,middle,bottom))
    if len(candidates) != 1:
        return None
    return (gray,cv2.invertAffineTransform(transform),*candidates[0])


def _joined_arms(labels, stats):
    """Group pen lifts only when all detached strokes look like nearby arms."""
    import cv2
    import numpy as np
    height,width = labels.shape
    substantial = [i for i,(_,_,_,_,area) in enumerate(stats) if i and area > 3]
    if not 2 <= len(substantial) <= 3:
        return None
    stem = max(substantial, key=lambda i:stats[i,cv2.CC_STAT_HEIGHT])
    x,y,w,h,_ = map(int,stats[stem])
    if h < .36*height:
        return None
    included = (labels == stem)
    distance = cv2.distanceTransform((~included).astype("uint8"), cv2.DIST_L2, 5)
    for i in substantial:
        if i == stem:
            continue
        a,b,c,d,_ = map(int,stats[i])
        arm = labels == i
        if (c < max(5,.20*h) or c < 1.8*d or d > .31*h or b+d > y+.75*h or
                distance[arm].min() > max(3.,.24*h) or a+c < x):
            return None
        included |= arm
    return included


def _letter(mask):
    """Detect a single stem, then measure where the arms join it."""
    import cv2
    import numpy as np
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n < 2:
        return ""
    main = 1 + int(stats[1:,cv2.CC_STAT_AREA].argmax())
    x,y,w,h,area = map(int,stats[main])
    selected = labels == main
    if mask.sum()-area > max(3, area*.045):
        selected = _joined_arms(labels, stats)
        if selected is None:
            return ""
        x,y,w,h = cv2.boundingRect(selected.astype("uint8"))
        area = int(selected.sum())
    height,width = mask.shape
    if (not .39*height <= h or w < height*.23 or w > width*.82 or
            not .23 < w/h < 1.7 or not .05 < area/(w*h) < .63 or
            x <= 0 or x+w >= width or abs((x+w/2)/width-.5) > .34):
        return ""
    if mask.sum()-area > max(3, area*.045):
        return ""
    ys, xs = np.where(selected[y:y+h, x:x+w])
    # Fit the stem from narrow rows only. Including the two arms of an F
    # biases a projection fit towards the opposite edge when the stem slants.
    leftmost, rightmost = np.full(h,w), np.zeros(h)
    np.minimum.at(leftmost,ys,xs)
    np.maximum.at(rightmost,ys,xs)
    narrow = (leftmost <= rightmost) & (rightmost-leftmost < .21*h) & (np.arange(h) > .16*h)
    if narrow.sum() < .35*h or not narrow[-3:].any():
        return ""
    slope,intercept = np.polyfit(np.flatnonzero(narrow),((leftmost+rightmost)/2)[narrow],1)
    d = xs - (slope*ys + intercept)
    if abs(slope) > .48 or len(np.unique(ys[abs(d) <= .10*h])) < .84*h:
        return ""
    # Estimate the centre from the lower stem, which should have no cross-stroke.
    lower = d[ys >= .77*h]
    if len(lower) < 2:
        return ""
    d = d - np.median(lower)
    if np.max(np.abs(lower-np.median(lower))) > .18*h:
        return ""
    # Count distinct arms away from the stem and reject corrections and fragments.
    def arms(side):
        reach = np.zeros(h)
        np.maximum.at(reach,ys,side*d)
        ranges = _runs(reach >= max(.15*h, 2.5))
        return [(a,b,max(reach[a:b+1])) for a,b in ranges]
    left,right = arms(-1),arms(1)
    if any(b-a+1 > .35*h for a,b,_ in left+right):
        return ""
    if len(left)==len(right)==1:
        a,b,l = left[0]
        c,e,r = right[0]
        if (max(a,c) <= .22*h and max(b,e) < .4*h and
                min(l,r) >= .16*h and min(l,r) >= .31*max(l,r)):
            return "T"
    if len(right)==2 and len(left)<=1:
        a,b,top = right[0]
        c,e,mid = right[1]
        if (a <= .19*h and b < .33*h and c-b >= .065*h and
                .27*h < (c+e)/2 < .72*h and min(top,mid) >= .22*h and
                (not left or (left[0][2] < .38*h and left[0][1] < .30*h))):
            return "F"
    return ""


def read(gray, count):
    """Return cells in physical order. A question mark requires a teacher."""
    import numpy as np
    layout = _grid(gray,count)
    if layout is None:
        return []
    image,inverse,edges,middle,bottom = layout
    h,w = image.shape
    cells = []
    for left,right in zip(edges,edges[1:]):
        x,r = left[1]+2,right[0]-1
        y,b = middle[1]+2,bottom[0]-1
        # Slight curvature can push a horizontal rule into the edge of one cell.
        margin = max(1,(b-y)//9)
        for _ in range(margin):
            if (image[y:y+2,x:r] < 185).mean(axis=1).max() > .55:
                y += 1
            if (image[b-2:b,x:r] < 185).mean(axis=1).max() > .55:
                b -= 1
        corners = np.array([[u,v,1.] for u in (left[0],right[1]) for v in (middle[0],bottom[1])]) @ inverse.T
        box = pdf.validate_box([float(corners[:,0].min()/w),float(corners[:,1].min()/h),
                                float(corners[:,0].max()/w),float(corners[:,1].max()/h)])
        tile = image[y:b,x:r]
        readings = {_letter((tile < t).astype("uint8")) for t in (120,178)}
        text = readings.pop() if len(readings)==1 else ""
        cells.append(dict(text=text or "[?]",box=box,kind="writing",
                          issues=[] if text else ["uncertain_table_cell"]))
    return cells


def recognize(path, page, entries, position):
    """Read the teacher-designated page locally. Never fall back to uploading it."""
    questions = sorted(entries, key=lambda q:q["tf_cell"]["column"])
    cells = []
    try:
        import cv2
        import numpy as np
    except (ImportError, OSError):
        failure = "table_runtime_missing"
    else:
        failure = "table_not_found"
        jpeg = pdf.render_page(path, page, max_side=2400)
        gray = cv2.imdecode(np.frombuffer(jpeg,"uint8"),cv2.IMREAD_GRAYSCALE)
        if gray is not None:
            try:
                cells = read(gray,len(questions))
            except (ValueError, cv2.error, ArithmeticError, np.linalg.LinAlgError):
                cells = []
    return dict(page=page, first=position == 1, student_id="", number=None, total=None,
                rotation=0, fingerprint=pdf.page_fingerprint(path,page), table_position=position,
                issues=[] if cells else [failure],
                regions=[dict(cell,qid=q["id"],table_column=q["tf_cell"]["column"])
                         for q,cell in zip(questions,cells)])


def mark(question, segments):
    """Exact match against the teacher's key. Unreadable cells receive no score."""
    reference = question["reference"]
    text = segments[0]["text"].strip() if len(segments) == 1 else ""
    valid = text in ("T","F") and reference in ("T","F")
    ok = valid and text == reference
    score = question["points"] if ok else 0 if valid else None
    flags = [] if ok else ["table_mismatch" if valid else "recognition"]
    basis = (f"Table entry {text} matches the confirmed key." if ok else
             f"Table entry {text} differs from the confirmed key {reference}." if valid else
             "Verify this cell on the original scan.")
    item = dict(id="TF",score=score,status="correct" if ok else "wrong" if valid else "uncertain",
                source=segments[0]["source"] if valid else "",quote=text if valid else "",
                reason=basis,reference=reference,error="none",caused_by="")
    opinion = dict(items=[item],score=score,problems=[] if valid else ["unclear_cell"],
                   flags=flags,summary=basis)
    return dict(standard=opinion,verification=None,independent=None,checks=[],
                flags=flags,review=not ok,method="local_tf")
