"""Bilingual choices for prompt drafts. The approved design stays untouched."""
from dataclasses import replace
from functools import lru_cache
from typing import NamedTuple, Optional

from cursor_studio.schema import ProjectManifest, load_default_states


class Pose(NamedTuple):
    label_zh: str
    label_en: str
    zh: str
    en: str


POSES = {
    "Normal": (
        Pose("捧在胸前", "Hold close", "正面直立，平视微笑，双肘收紧，双手在胸前轻捧一件小饰物，轮廓紧凑对称",
             "Face forward, upright, eyes open with a small smile. Tuck both elbows in and cup one small charm at the chest for a compact, symmetric outline"),
        Pose("抬手问好", "Small wave", "头微偏向画面左侧，睁眼浅笑，画面右侧的手在脸旁挥手，另一手垂下，肩膀放松",
             "Tip the head slightly left, eyes open in a soft smile. Wave beside the cheek on the viewer’s right, other arm down, shoulders relaxed"),
        Pose("双手背后", "Hands behind", "挺胸平视，双眼明亮，嘴角轻扬，双手藏在身后，胸前无遮挡，轮廓窄而直",
             "Stand tall with bright open eyes and a small smile. Hide both hands behind the back, leaving the chest clear and the silhouette narrow"),
    ),
    "Help": (
        Pose("托腮思考", "Ponder", "头歪向左肩，单眉挑高，视线朝右上，一手托下巴，另一手托肘",
             "Tip the head to the left shoulder, raise one brow, look up right and prop the chin on one hand with the other supporting the elbow"),
        Pose("侧耳倾听", "Listen", "向画面右侧探身，睁圆眼睛，嘴微张，单手拢在耳旁，手肘向外",
             "Lean right with round eyes and parted lips. Cup one ear with the elbow pointing out"),
    ),
    "Working": (
        Pose("低头敲键", "Type", "头略低，目光专注向下，嘴唇抿紧，两手平放在胸前小键盘上敲击",
             "Lower the chin, focus downward with lips pressed and tap a small horizontal keyboard with both hands"),
        Pose("整理卡片", "Sort cards", "身体略向左转，目光看向下方，一手抱一叠卡片，另一手抽出最上面一张",
             "Turn slightly left, eyes down. Cradle a stack of cards in one arm and slide the top card out with the other hand"),
    ),
    "Busy": (
        Pose("慌张抱头", "Clutch head", "上身明显向画面右侧倾斜，眉头高挑，双眼睁圆，嘴张成圆形，双手按住头两侧，双肘向外张开，额角一滴汗",
             "Lean strongly to the viewer’s right. Raise brows, open eyes wide, form a round open mouth. Press both hands to the sides of the head, elbows flared, one sweat bead at the temple"),
        Pose("抢救文件", "Catch papers", "身体向画面左前方猛扑，眉毛挤紧，张嘴惊呼，双臂一高一低伸向左侧，接住两张倾倒的空白纸",
             "Lunge forward to the left with pinched brows and a startled open mouth. Extend both arms left at different heights to catch two falling blank sheets"),
        Pose("手忙脚乱", "Arms flying", "后仰缩肩，挤闭双眼，咧嘴紧张，双臂向两侧上方张成大 V 形，手掌张开",
             "Recoil with hunched shoulders, squeezed eyes and a tense grimace. Throw both arms up and out in a wide V with palms spread"),
    ),
    "Precision": (
        Pose("放大观察", "Inspect", "脸凑近圆形放大镜，一只眼透过镜片睁大，另一只眼闭起，手柄斜向下",
             "Peer close through a round magnifier with one wide eye and the other shut, handle angled down"),
        Pose("对准焦点", "Frame detail", "头部前探，眯起一只眼，双手在另一只眼前围出方形取景框",
             "Lean forward, squint one eye and form a square viewfinder with both hands at the other eye"),
    ),
    "Text": (
        Pose("摊书阅读", "Read book", "低头垂眼，轻轻微笑，双手各握一边摊开的书，书页形成宽 V 形",
             "Lower the gaze with a quiet smile. Hold an open book by both edges in a broad V"),
        Pose("指读一行", "Trace a line", "略向右侧脸，眼神跟着指尖，一手举起竖直纸页，另一手横向指读，无可见文字",
             "Turn slightly right and follow a fingertip with the eyes. Hold a blank page upright and trace a line across it"),
    ),
    "HandWriting": (
        Pose("伏案写字", "Write", "俯身专注看纸面，一手压住便签，另一手斜握短笔，笔尖落在纸上",
             "Bend over a note with focused eyes. Pin it with one hand, pressing the tip of a slanted pen to the page"),
        Pose("扬笔收锋", "Brush flourish", "抬眉露齿笑，身体偏左，一手抱纸卷，一手把粗毛笔向右上方挥起",
             "Lean left, brows up and grinning. Hug a scroll and sweep a thick brush up to the right"),
    ),
    "Unavailable": (
        Pose("交叉拒绝", "Cross arms", "鼓腮皱眉，双前臂在胸前交叉成清晰的大 X，手掌朝外",
             "Puff cheeks and frown. Cross both forearms into a large X in front of the chest, palms out"),
        Pose("伸掌制止", "Stop palm", "头向后缩，严肃抿嘴，单掌朝镜头推到肩高，另一手叉腰",
             "Pull the head back, lips tight. Push one palm toward the viewer at shoulder height and plant the other hand on the hip"),
    ),
    "Vertical": (
        Pose("比量高度", "Measure height", "抬眼仰头，上下两手掌相对，一手高过头顶，一手平放在胸前",
             "Look upward. Face the palms toward each other, one above the head and one flat at chest level"),
        Pose("向上伸展", "Stretch up", "双眼弯起，双手交握向头顶正上方伸展，上身拉直",
             "Smile with curved eyes and stretch clasped hands directly overhead, torso tall"),
    ),
    "Horizontal": (
        Pose("左右拉开", "Stretch wide", "脸朝正前方，咬紧牙关，双手在肩高向左右拉紧一条短带",
             "Face forward with gritted teeth. Pull a short band taut horizontally at shoulder level"),
        Pose("平举推墙", "Push apart", "双眼向左看，两臂在同一高度左右平伸，手掌竖起向外推",
             "Glance left, extend both arms level to either side and press upright palms outward"),
    ),
    "Diagonal1": (
        Pose("左高右低", "High left", "看向画面左上，左上方一手伸高，右下方一手压低，双臂连成从左上到右下的斜线",
             "Look up left and stretch one arm high on the viewer’s left, the other low on the right, forming a top-left to bottom-right diagonal"),
        Pose("斜抱长枕", "Hug cushion", "脸颊贴住长枕上端，双眼委屈，长枕从画面左上斜抱到右下",
             "Press a cheek against a long cushion, eyes pleading. Hug it from upper left to lower right"),
    ),
    "Diagonal2": (
        Pose("右高左低", "High right", "看向画面右上，右上方一手伸高，左下方一手压低，双臂从右上伸到左下",
             "Look up right and reach high on the viewer’s right, low on the left, forming the opposite diagonal from top right to bottom left"),
        Pose("倚枕小憩", "Rest on pillow", "闭眼安睡，脸向右靠，枕头从画面右上斜放到左下，双手叠在枕下",
             "Sleep with eyes closed, leaning right on a pillow sloping from upper right to lower left, hands stacked under it"),
    ),
    "Move": (
        Pose("搬起箱子", "Lift box", "抿嘴用力，上身后仰，双手从底部托起一个方箱，两肘弯曲",
             "Lean back with a determined mouth, elbows bent and both hands lifting a square box from below"),
        Pose("侧身推箱", "Push box", "向右侧身前倾，咬牙，双臂向前推压右侧箱子的边缘",
             "Turn and lean to the right, teeth clenched, pushing both hands against the side of a box"),
    ),
    "Alternate": (
        Pose("举手点赞", "Thumbs up", "闭眼大笑，一只手在脸旁高高竖起拇指，另一只手叉腰",
             "Laugh with eyes closed, giving a high thumbs-up beside the cheek with the other hand on the hip"),
        Pose("举手示意", "Volunteer", "挺直身体，眼睛发亮，一手举过头顶，另一手指向自己",
             "Stand straight, eyes bright, one arm straight up and the other hand pointing toward the chest"),
    ),
    "Link": (
        Pose("递出热茶", "Offer tea", "向前探身，弯眼微笑，两手一起把圆杯递向镜头",
             "Lean toward the viewer with smiling eyes, offering a round cup forward in both hands"),
        Pose("伸手邀请", "Invite", "侧身回望，温柔微笑，一手向前摊开邀请，另一手贴在心口",
             "Look back over one shoulder with a warm smile, one palm extended in invitation and the other hand over the heart"),
    ),
    "Pin": (
        Pose("标记地图", "Mark map", "低头睁圆双眼，左手展开折叠地图，右手食指垂直点在地图中央",
             "Look down wide-eyed, unfold a map in one hand and point straight down at its center with the other"),
        Pose("指引方向", "Show way", "转脸朝画面右侧，嘴微张，一手握竖直路牌，另一手指向右方，牌面留白",
             "Turn right with parted lips. Grip an upright blank signpost with one hand and point right with the other"),
    ),
    "Person": (
        Pose("开心用餐", "Enjoy snack", "双眼幸福弯起，脸颊鼓起，一手捧碗，另一手举小勺到嘴边",
             "Close eyes in delight, cheeks full. Hold a bowl in one hand and lift a spoon to the mouth with the other"),
        Pose("介绍自己", "Introduce self", "面向镜头，自信露齿笑，双手拇指同时朝内指向自己，双肘展开",
             "Face the viewer with a confident grin, both thumbs pointing inward to the chest and elbows out"),
    ),
}


@lru_cache(maxsize=1)
def _defaults():
    return {st["key"]: st["pose_prompt"] for st in load_default_states()}


def _current_pose(st: dict) -> Pose:
    """Respect imported/custom poses unless the user explicitly selects a preset."""
    key, text = st["key"], st["pose_prompt"]
    variants = POSES.get(key, ())
    if variants and text == _defaults().get(key):
        return variants[0]
    for pose in variants:
        if text in (pose.zh, pose.en):
            return pose
    return Pose("作品原动作", "Project pose", text, text)


def pose_menu(st: dict) -> list[dict]:
    base = _current_pose(st)
    return [dict(value="", **base._asdict())] + [
        dict(value=str(i), **option._asdict()) for i, option in enumerate(POSES.get(st["key"], ()))
        if option != base
    ]


def pose_text(st: dict, lang: str) -> str:
    pose = _current_pose(st)
    return pose.zh if lang == "zh" else pose.en


def prompt_draft(manifest: ProjectManifest, choices: Optional[dict] = None) -> ProjectManifest:
    """Overlay only allowlisted actions on a transient copy for card/pack generation."""
    if choices is None:
        choices = {}
    if not isinstance(choices, dict) or choices.keys() - {st["key"] for st in manifest.states}:
        raise ValueError("Invalid pose choices")
    states = []
    for st in manifest.states:
        key = st["key"]
        if key not in choices:
            pose = _current_pose(st)
        else:
            index = choices[key]
            variants = POSES.get(key, ())
            if type(index) is not int or not 0 <= index < len(variants):
                raise ValueError(f"Invalid pose choice for {key}")
            pose = variants[index]
        states.append(dict(st, pose_prompt=pose.en))
    return replace(manifest, states=states)
