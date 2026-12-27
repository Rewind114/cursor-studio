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


_GESTURES = {
    "Normal": (
        Pose("捧在胸前", "Hold close", "正面直立，平视微笑，双肘收紧，双手在胸前轻捧一件小饰物，轮廓紧凑对称",
             "Face forward, upright, eyes open with a small smile. Tuck both elbows in and cup one small charm at the chest for a compact, symmetric outline"),
        Pose("抬手问好", "Small wave", "头微偏向画面左侧，睁眼浅笑，画面右侧的手在脸旁挥手，另一手垂下，肩膀放松",
             "Tip the head slightly left, eyes open in a soft smile. Wave beside the cheek on the viewer’s right, other arm down, shoulders relaxed"),
        Pose("双手背后", "Hands behind", "挺胸平视，双眼明亮，嘴角轻扬，双手藏在身后，胸前无遮挡，轮廓窄而直",
             "Stand tall with bright open eyes and a small smile. Hide both hands behind the back, leaving the chest clear and the silhouette narrow"),
        Pose("侧身敬礼", "Salute", "身体偏左，右掌斜靠眉梢，左掌平贴心口，目光平视，抬眉含笑",
             "Angle left, salute at the brow with the right hand, left palm over heart, brows up and smiling straight ahead"),
    ),
    "Help": (
        Pose("托腮思考", "Ponder", "头歪向左肩，单眉挑高，视线朝右上，一手托下巴，另一手托肘",
             "Tip the head to the left shoulder, raise one brow, look up right and prop the chin on one hand with the other supporting the elbow"),
        Pose("侧耳倾听", "Listen", "向画面右侧探身，睁圆眼睛，嘴微张，单手拢在耳旁，手肘向外",
             "Lean right with round eyes and parted lips. Cup one ear with the elbow pointing out"),
        Pose("翻查指南", "Read a guide", "略仰头皱眉，目光瞟向左上，嘴微张，左手托书，右手竖起食指",
             "Tilt up, knit brows and glance upper left, lips parted, supporting a book in the left hand and raising a right index finger"),
        Pose("摊手询问", "Ask why", "双肩耸起，头向右偏，双眉一高一低，正视撇嘴，左右掌朝上摊开",
             "Shrug with head tipped right, uneven brows and a questioning pout, both palms turned up on either side"),
    ),
    "Working": (
        Pose("低头敲键", "Type", "头略低，目光专注向下，嘴唇抿紧，两手平放在胸前小键盘上敲击",
             "Lower the chin, focus downward with lips pressed and tap a small horizontal keyboard with both hands"),
        Pose("整理卡片", "Sort cards", "身体略向左转，目光看向下方，一手抱一叠卡片，另一手抽出最上面一张",
             "Turn slightly left, eyes down. Cradle a stack of cards in one arm and slide the top card out with the other hand"),
        Pose("拧紧齿轮", "Tune gear", "低头挑眉，目视胸前齿轮，嘴角略扬，左手扶轮右手用扳手斜拧",
             "Look down at a gear with lifted brows and a small grin, steady it left-handed and turn a wrench diagonally with the right"),
        Pose("清点进度", "Check progress", "侧脸专注眯眼，皱眉抿嘴，右手举起计时器，左手环抱文件夹",
             "Turn sideways, narrow eyes and press lips in concentration, right hand holds a timer up, left arm hugs a folder"),
    ),
    "Busy": (
        Pose("慌张抱头", "Clutch head", "上身明显向画面右侧倾斜，眉头高挑，双眼睁圆，嘴张成圆形，双手按住头两侧，双肘向外张开，额角一滴汗",
             "Lean strongly to the viewer’s right. Raise brows, open eyes wide, form a round open mouth. Press both hands to the sides of the head, elbows flared, one sweat bead at the temple"),
        Pose("抢救文件", "Catch papers", "身体向画面左前方猛扑，眉毛挤紧，张嘴惊呼，双臂一高一低伸向左侧，接住两张倾倒的空白纸",
             "Lunge forward to the left with pinched brows and a startled open mouth. Extend both arms left at different heights to catch two falling blank sheets"),
        Pose("手忙脚乱", "Arms flying", "后仰缩肩，挤闭双眼，咧嘴紧张，双臂向两侧上方张成大 V 形，手掌张开",
             "Recoil with hunched shoulders, squeezed eyes and a tense grimace. Throw both arms up and out in a wide V with palms spread"),
        Pose("飞奔赶时", "Race time", "身体前倾，眉高眼圆望向画面右方，张口急喘，左臂向前冲，右臂向后挥",
             "Lean forward and gasp with wide eyes and high brows looking right, thrust the left arm forward and swing the right arm back"),
    ),
    "Precision": (
        Pose("放大观察", "Inspect", "脸凑近圆形放大镜，一只眼透过镜片睁大，另一只眼闭起，手柄斜向下",
             "Peer close through a round magnifier with one wide eye and the other shut, handle angled down"),
        Pose("对准焦点", "Frame detail", "头部前探，眯起一只眼，双手在另一只眼前围出方形取景框",
             "Lean forward, squint one eye and form a square viewfinder with both hands at the other eye"),
        Pose("瞄准靶心", "Sight target", "向左侧身，压眉闭一眼，抿紧嘴，右臂平直指向目标，左手托住右腕",
             "Turn left, brow lowered, close one eye and press lips, point the right arm straight at the target with left hand bracing wrist"),
        Pose("夹起细珠", "Pick a bead", "左肩抬高，俯脸聚焦，皱眉噘嘴，左手捧小盘右手用镊子夹起一颗珠子",
             "Lift left shoulder, peer down with furrowed brows and pursed lips, hold a tray left-handed and lift one bead with tweezers in the right"),
    ),
    "Text": (
        Pose("摊书阅读", "Read book", "低头垂眼，轻轻微笑，双手各握一边摊开的书，书页形成宽 V 形",
             "Lower the gaze with a quiet smile. Hold an open book by both edges in a broad V"),
        Pose("指读一行", "Trace a line", "略向右侧脸，眼神跟着指尖，一手举起竖直纸页，另一手横向指读，无可见文字",
             "Turn slightly right and follow a fingertip with the eyes. Hold a blank page upright and trace a line across it"),
        Pose("展开卷轴", "Read scroll", "身体稍后仰，双眉微抬，目光由左至右，嘴唇轻启，两手横展一幅空白卷轴",
             "Lean back slightly, brows raised, eyes scanning left to right, lips parted, both hands unroll a blank scroll horizontally"),
        Pose("举页朗读", "Recite", "仰脸舒眉，眼看左手高举的单页，嘴张开朗读，右手按在胸口",
             "Face up with relaxed brows, read aloud from a raised blank sheet in the left hand, right hand on chest"),
    ),
    "HandWriting": (
        Pose("伏案写字", "Write", "俯身专注看纸面，一手压住便签，另一手斜握短笔，笔尖落在纸上",
             "Bend over a note with focused eyes. Pin it with one hand, pressing the tip of a slanted pen to the page"),
        Pose("扬笔收锋", "Brush flourish", "抬眉露齿笑，身体偏左，一手抱纸卷，一手把粗毛笔向右上方挥起",
             "Lean left, brows up and grinning. Hug a scroll and sweep a thick brush up to the right"),
        Pose("空中画弧", "Air sketch", "右倾挑眉，眼追笔尖，咧嘴笑，左手叉腰，右手从上向下挥笔",
             "Tip right with a grin and lifted brows following the tip, left hand on hip and right hand sweeping a pen down"),
        Pose("削笔备写", "Sharpen pencil", "低头看向左下，眉心收拢，微噘嘴，左手捏笔刀右手斜握短铅笔",
             "Look down left with knitted brows and a small pout, hold a sharpener in the left hand and a slanted pencil in the right"),
    ),
    "Unavailable": (
        Pose("交叉拒绝", "Cross arms", "鼓腮皱眉，双前臂在胸前交叉成清晰的大 X，手掌朝外",
             "Puff cheeks and frown. Cross both forearms into a large X in front of the chest, palms out"),
        Pose("伸掌制止", "Stop palm", "头向后缩，严肃抿嘴，单掌朝镜头推到肩高，另一手叉腰",
             "Pull the head back, lips tight. Push one palm toward the viewer at shoulder height and plant the other hand on the hip"),
        Pose("护盾防御", "Raise shield", "后仰缩肩，双眉压低，警觉侧视，牙关紧咬，双手把圆盾挡在胸口",
             "Recoil with hunched shoulders, frown sideways and grit teeth, grip a round shield across the chest with both hands"),
        Pose("转身拒绝", "Turn away", "身体向左转，抬下巴，扬眉闭眼撇嘴，左手背后，右手向画面右侧挥开",
             "Turn left, chin up, brows raised and eyes closed in a pout, left hand behind the back and right hand waving away to the right"),
    ),
    "Vertical": (
        Pose("比量高度", "Measure height", "抬眼仰头，上下两手掌相对，一手高过头顶，一手平放在胸前",
             "Look upward. Face the palms toward each other, one above the head and one flat at chest level"),
        Pose("向上伸展", "Stretch up", "双眼弯起，双手交握向头顶正上方伸展，上身拉直",
             "Smile with curved eyes and stretch clasped hands directly overhead, torso tall"),
        Pose("升起气球", "Let balloon rise", "抬头眼睛追随上方气球，挑眉张口，左手高举气球绳，右手向下压低",
             "Look up after a rising balloon, brows raised and mouth open, left arm holds string high and right palm presses down low"),
        Pose("压缩弹簧", "Compress spring", "低头咬牙，眉头紧锁，盯着胸前竖直弹簧，双掌上下按压弹簧",
             "Bend down and grit teeth, frowning at a vertical spring between both palms pressing inward from top and bottom"),
    ),
    "Horizontal": (
        Pose("左右拉开", "Stretch wide", "脸朝正前方，咬紧牙关，双手在肩高向左右拉紧一条短带",
             "Face forward with gritted teeth. Pull a short band taut horizontally at shoulder level"),
        Pose("平举推墙", "Push apart", "双眼向左看，两臂在同一高度左右平伸，手掌竖起向外推",
             "Glance left, extend both arms level to either side and press upright palms outward"),
        Pose("横抱长卷", "Carry a roll", "向左歪头，眼睛弯起，舒眉微笑，左右臂环住横向长卷两端",
             "Tilt left, brows soft and eyes smiling, embrace the ends of a broad horizontal roll with both arms"),
        Pose("平衡托盘", "Balance trays", "双臂平伸各托一只浅盘，眉毛一高一低，偏脸看左手，嘴抿成一线",
             "Balance a small tray on each level outstretched arm, brows uneven, head turned to watch left hand with lips pressed"),
    ),
    "Diagonal1": (
        Pose("左高右低", "High left", "看向画面左上，左上方一手伸高，右下方一手压低，双臂连成从左上到右下的斜线",
             "Look up left and stretch one arm high on the viewer’s left, the other low on the right, forming a top-left to bottom-right diagonal"),
        Pose("斜抱长枕", "Hug cushion", "脸颊贴住长枕上端，双眼委屈，长枕从画面左上斜抱到右下",
             "Press a cheek against a long cushion, eyes pleading. Hug it from upper left to lower right"),
        Pose("向左上放纸鸢", "Fly a kite", "仰脸笑望左上角，眉梢高扬，左手牵线放飞小纸鸢，右手在画面右下方握线轴",
             "Smile up left at a tiny kite with raised brows, left hand guiding its string and right hand holding the spool low right"),
        Pose("斜举画板", "Lift board", "上身后靠，眉微皱，瞟向左上，嘴角抿紧，双掌托住左上到右下的斜画板",
             "Lean back, brows knit, glance upper left with tight lips, both palms support a board angled from top left to bottom right"),
    ),
    "Diagonal2": (
        Pose("右高左低", "High right", "看向画面右上，右上方一手伸高，左下方一手压低，双臂从右上伸到左下",
             "Look up right and reach high on the viewer’s right, low on the left, forming the opposite diagonal from top right to bottom left"),
        Pose("倚枕小憩", "Rest on pillow", "闭眼安睡，脸向右靠，枕头从画面右上斜放到左下，双手叠在枕下",
             "Sleep with eyes closed, leaning right on a pillow sloping from upper right to lower left, hands stacked under it"),
        Pose("右上摘果", "Pluck fruit", "伸长脖子看向右上，眉扬嘴圆，右臂高伸去摘果子，左手在画面左下方托篮",
             "Stretch and reach for fruit high right, gaze up right with raised brows and round mouth, left hand holding a basket low left"),
        Pose("斜拉弓弦", "Draw a bow", "向右上瞄准，单眼眯起压眉，嘴紧闭，右手举弓，左手向左下拉弦",
             "Aim up right, squint with lowered brows and tight lips, right hand holds bow high, left hand draws string down left"),
    ),
    "Move": (
        Pose("搬起箱子", "Lift box", "抿嘴用力，上身后仰，双手从底部托起一个方箱，两肘弯曲",
             "Lean back with a determined mouth, elbows bent and both hands lifting a square box from below"),
        Pose("侧身推箱", "Push box", "向右侧身前倾，咬牙，双臂向前推压右侧箱子的边缘",
             "Turn and lean to the right, teeth clenched, pushing both hands against the side of a box"),
        Pose("拖拽绳索", "Pull rope", "身体后仰向左，眼看画面右侧，眉压低咬紧牙，两手叠握一根横绳",
             "Lean back to the left, look right with low brows and clenched teeth, both hands staggered on a taut rope"),
        Pose("肩扛行李", "Carry luggage", "上身右倾，左肩扛软包，左手护包，右臂摆出平衡，抬眉喘气望前",
             "Tip right carrying a bag on left shoulder, steady it with left hand and reach right arm for balance, brows raised and panting forward"),
    ),
    "Alternate": (
        Pose("举手点赞", "Thumbs up", "闭眼大笑，一只手在脸旁高高竖起拇指，另一只手叉腰",
             "Laugh with eyes closed, giving a high thumbs-up beside the cheek with the other hand on the hip"),
        Pose("举手示意", "Volunteer", "挺直身体，眼睛发亮，一手举过头顶，另一手指向自己",
             "Stand straight, eyes bright, one arm straight up and the other hand pointing toward the chest"),
        Pose("高举奖章", "Show medal", "下巴抬高，弯眉大笑看向镜头，双手把圆奖章举过头顶",
             "Chin up, look ahead with arched brows and an open laugh, both hands lifting a round medal overhead"),
        Pose("自信抱臂", "Confident stance", "正面挺胸，右眉挑高，侧目自信微笑，双臂交叠抱胸，手掌藏到肘后",
             "Stand tall, right brow lifted, glance sideways with a smirk, fold arms with hands tucked behind elbows"),
    ),
    "Link": (
        Pose("递出热茶", "Offer tea", "向前探身，弯眼微笑，两手一起把圆杯递向镜头",
             "Lean toward the viewer with smiling eyes, offering a round cup forward in both hands"),
        Pose("伸手邀请", "Invite", "侧身回望，温柔微笑，一手向前摊开邀请，另一手贴在心口",
             "Look back over one shoulder with a warm smile, one palm extended in invitation and the other hand over the heart"),
        Pose("双手比心", "Heart hands", "头向画面右边倾斜，双眉舒展，目光温柔，笑着用双手在胸前比心",
             "Tilt head right, smile softly at viewer with relaxed brows, form a heart in front of the chest using both hands"),
        Pose("连接圆环", "Connect rings", "头部略低，屏息抬眉，视线集中于两只圆环，左右手各握一环向中间相扣",
             "Chin slightly down, raised brows and closed lips, focus on two rings, one in each hand, linking them at center"),
    ),
    "Pin": (
        Pose("标记地图", "Mark map", "低头睁圆双眼，左手展开折叠地图，右手食指垂直点在地图中央",
             "Look down wide-eyed, unfold a map in one hand and point straight down at its center with the other"),
        Pose("指引方向", "Show way", "转脸朝画面右侧，嘴微张，一手握竖直路牌，另一手指向右方，牌面留白",
             "Turn right with parted lips. Grip an upright blank signpost with one hand and point right with the other"),
        Pose("插旗定位", "Plant flag", "侧身俯向右下，眉心收紧，眼盯旗杆底端，咬牙双手上下握小旗杆向下插",
             "Turn and lean down right, knit brows and grit teeth, watch the pole tip as both hands plant a small flag"),
        Pose("掌上指南针", "Hold compass", "身体挺直，惊喜扬眉张嘴，视线朝下，左掌托圆指南针，右手遮眉远眺",
             "Stand straight with delighted raised brows and open mouth, look down at a compass in left palm, right hand shading the brow"),
    ),
    "Person": (
        Pose("开心用餐", "Enjoy snack", "双眼幸福弯起，脸颊鼓起，一手捧碗，另一手举小勺到嘴边",
             "Close eyes in delight, cheeks full. Hold a bowl in one hand and lift a spoon to the mouth with the other"),
        Pose("介绍自己", "Introduce self", "面向镜头，自信露齿笑，双手拇指同时朝内指向自己，双肘展开",
             "Face the viewer with a confident grin, both thumbs pointing inward to the chest and elbows out"),
        Pose("递出名片", "Offer card", "微鞠躬，弯眉含笑看向观众，双手托着空白名片递向镜头",
             "Bow slightly and smile at viewer with curved brows, both hands offering a blank calling card to the camera"),
        Pose("热情招呼", "Call out", "脸转向左侧，挑眉张嘴笑，右掌拢在嘴边呼唤，左手举高挥动",
             "Face left with a raised brow and wide grin, cup right hand around the mouth and wave the left overhead"),
    ),
}


# Each entry finishes one gesture, in the same order as its menu. A short
# common shot specification keeps even the longest analysis override <400 chars.
_DIRECTION = {
    "Normal": (
        ("舒眉居中，别遮住下巴", "Relax brows, center weight, keep chin clear"),
        ("舒眉平视，重心左移，右肘外弧别高过眼", "Soft brows, gaze ahead, weight left, curve right elbow below eyes"),
        ("眉平头正，重心居中，别露出指尖", "Level head and brows, center weight, hide fingertips"),
        ("重心偏左，右肘成尖角，别挡眼", "Weight left, pointed right elbow, leave eye clear")),
    "Help": (
        ("噘嘴左倾，左手托腮右手托肘，三角轮廓别合拢", "Pout, lean left, left hand at chin and right under elbow, keep triangular gap"),
        ("偏头右望挑眉，右手拢耳，左手下垂，别挡耳", "Head and gaze right, raised brows, right hand at ear, left down, keep ear visible"),
        ("重心压左，右指竖直，别让书遮脸", "Weight left, right index vertical, keep book below face"),
        ("重心居中，双肘下坠成浅 W，别平推", "Weight centered, elbows down for a shallow W, avoid horizontal pushes")),
    "Working": (
        ("平眉前倾，平肘形成短横线，别遮按键", "Flat brows, weight forward, short level elbow line, show keys"),
        ("低头扬眉微笑，重心靠左，左臂抱纸右手上提，别画成散落", "Chin down, brows up, smile, weight left, cradle left, pull up right, keep stack neat"),
        ("重心前压，手肘错开，别让扳手悬空", "Weight forward, offset elbows, keep wrench in contact"),
        ("目视右上，重心压左，右高左低，别挡表盘", "Look upper right, weight left, high right and low left, show dial")),
    "Busy": (
        ("头随肩向右，直视前方，双肘成菱形，别像伸懒腰", "Head right, gaze forward, diamond elbows, avoid a relaxed stretch"),
        ("低头盯纸，左高右低，外轮廓前冲，别遮嘴", "Head down, eyes on paper, left high, right low, lunging outline, keep mouth visible"),
        ("头向后仰，双眉拧紧，别画成欢呼", "Head back, knit brows, avoid a celebratory pose"),
        ("压低下巴，两肘成锐角，别让两臂并排", "Chin low, sharp elbows, separate the arm silhouettes")),
    "Precision": (
        ("低头锁眉抿嘴，右手握柄左手托肘，圆镜别盖双眼", "Lean down, knit brows, tight lips, right hand grips, left braces elbow, lens over one eye only"),
        ("眉压低抿嘴直视，双肘展开，别挡住取景眼", "Low brows, tight lips, look ahead, elbows out, keep viewing eye clear"),
        ("重心向左，视线沿右臂，别画成挥手", "Weight left, sight down right arm, avoid waving"),
        ("重心压低，手肘一高一低，镊尖别离珠", "Weight low, stagger elbows, keep tips touching bead")),
    "Text": (
        ("俯头舒眉，重心居中，书别遮嘴", "Chin down, soft brows, weight centered, book below mouth"),
        ("扬眉抿嘴，右倾，左手举页右手横指，纸边别贴脸", "Raised brows, lips pressed, lean right, left hand holds page, right traces, separate page from face"),
        ("仰头，肘低卷轴高，别画成拉绳", "Chin up, elbows below scroll, avoid a rope silhouette"),
        ("重心偏右，左臂高出肩线，别遮眼", "Weight right, left arm above shoulder, keep eyes clear")),
    "HandWriting": (
        ("低头压眉抿嘴，左手压纸右手持笔，别让笔尖悬空", "Head down, brows low, lips tight, left pins paper, right writes, tip touches page"),
        ("仰头目追笔尖，左抱右挥，刷毛别挡脸", "Head up watching brush, left hugs, right sweeps, keep bristles clear of face"),
        ("偏头朝右，右肘外弧，笔别贴脸", "Head right, curved right elbow out, keep pen off face"),
        ("重心偏左，肘内收，刀笔要接触", "Weight left, elbows in, join pencil and sharpener")),
    "Unavailable": (
        ("正面直视噘嘴，重心后收，别遮下巴", "Face forward, stare ahead, pout, weight back, leave chin visible"),
        ("皱眉直视，重心后收，右掌前伸左肘外张，别挡眼", "Frown straight ahead, weight back, right palm forward, left elbow out, show eyes"),
        ("下巴内收，圆盾低于嘴，别让手穿盾", "Chin tucked, round shield below mouth, keep grip behind rim"),
        ("重心偏左，右肘外展，别画成招手", "Weight left, right elbow out, avoid a friendly wave")),
    "Vertical": (
        ("挑眉张圆嘴，重心上提，左高右低，掌心别错位", "Brows up, round mouth, weight up, left high, right low, align palms"),
        ("仰脸弯眉微笑向上看，肘贴耳成窄柱，别裁指尖", "Look up, chin raised, arched brows, smile, narrow upright elbows by ears, keep fingertips"),
        ("重心拔高，细长轮廓，别裁掉气球", "Lift weight, tall outline, keep balloon fully visible"),
        ("重心前压，左上右下，弹簧别弯", "Weight forward, left high, right low, keep spring straight")),
    "Horizontal": (
        ("皱眉直视，重心居中，别把带子拉斜", "Frown straight ahead, center weight, keep band level"),
        ("头左转，皱眉抿嘴，重心居中，别裁手掌", "Head left, brows knit, lips tight, centered weight, keep both palms"),
        ("平视，重心略左，卷轴别遮脸", "Gaze forward, weight slightly left, keep roll below face"),
        ("重心向右平衡，托盘别倾斜", "Counterweight right, keep trays level")),
    "Diagonal1": (
        ("左仰挑眉微笑，重心向左上，别两肘平齐", "Head up left, raised brows, smile, weight upper left, avoid level elbows"),
        ("左歪垂眉下视噘嘴，左抱右托，枕别遮嘴", "Lean left, sad brows, gaze down, pout, hug left and support right, show mouth"),
        ("重心上提，肘间拉开，别裁纸鸢", "Lift weight, spread elbows, keep kite inside frame"),
        ("头左偏，左掌高右掌低，别挡眼", "Head left, left palm high and right low, leave eyes clear")),
    "Diagonal2": (
        ("抬头压眉咬牙，重心右上，右肘绷直，别照搬左上姿势", "Chin up, low brows, grit teeth, weight upper right, straight right elbow, avoid a simple flip"),
        ("眉松嘴闭，重心沉向右侧，双肘收紧，枕别遮眼", "Relaxed brows, lips shut, sink right, elbows tucked, keep eyes visible"),
        ("下巴上扬，重心右移，别让果子悬空", "Chin up, shift right, touch fruit with fingertips"),
        ("扭头右上，重心压左，双肘对拉，别让弦穿脸", "Head upper right, weight left, opposing elbows, keep string clear of face")),
    "Move": (
        ("仰头压眉下视，箱底水平，别遮下巴", "Chin up, low brows, gaze down, level box base below chin"),
        ("低头皱眉右视，两臂平行，别让手穿箱", "Head low, frown right, parallel arms, palms against box surface"),
        ("头向右转，双肘向左突出，绳别松", "Head right, elbows jut left, keep rope taut"),
        ("头右偏，两肩错开，包别遮脸", "Head right, stagger shoulders, keep bag off face")),
    "Alternate": (
        ("仰头弯眉，重心上提，右手点赞左手叉腰，别贴脸", "Chin up, arched brows, rise, right thumb up, left hand on hip, clear cheek"),
        ("仰头挑眉笑望上方，右举左指，别裁手掌", "Look up, chin high, raised brows, smile, raise right and point left hand inward, keep palm"),
        ("重心上提，手臂拱形，奖章别贴头", "Lift weight, arched arms, separate medal from head"),
        ("下巴抬高，重心居中，肘外展，别像拒绝的 X", "Chin high, weight centered, elbows out, avoid refusal X")),
    "Link": (
        ("微低头舒眉平视，双肘并拢，杯别遮嘴", "Chin low, soft brows, gaze ahead, elbows together, keep cup below mouth"),
        ("偏头舒眉回看观众，重心后移，右掌前伸左手护胸，别像制止", "Head turned, soft brows, gaze back at viewer, weight back, right palm up, left at heart, avoid stop gesture"),
        ("重心偏右，两肘围出圆弧，指尖别断开", "Weight right, round elbows, join fingertips"),
        ("重心前移，双肘展开，环别画成一只", "Weight forward, elbows out, show two distinct rings")),
    "Pin": (
        ("挑眉张圆嘴，重心向前，右肘抬高，指尖别离地图", "Brows up, round mouth, weight forward, right elbow high, fingertip on map"),
        ("扬眉右望，重心偏右，左握牌右指，别挡牌面", "Raised brows, gaze and weight right, left grips and right points, leave sign clear"),
        ("低头，左手在上右手在下，旗面别贴脸", "Head down, left hand above right, keep flag clear of face"),
        ("低头，重心居中，右肘外展，别遮瞳孔", "Head down, centered weight, right elbow out, keep pupils visible")),
    "Person": (
        ("俯头弯眉闭嘴，重心前倾，左手捧碗右手举勺，别盖脸", "Chin down, arched brows, lips shut, lean forward, left holds bowl, right lifts spoon, keep face clear"),
        ("昂首扬眉平视，重心居中，别把拇指朝外", "Chin up, brows raised, gaze ahead, centered weight, avoid outward thumbs"),
        ("微低头，重心前移，双肘内收，名片别遮脸", "Chin low, weight forward, elbows in, keep card below face"),
        ("左望，重心偏左，左肘高右肘低，别遮嘴", "Gaze and weight left, left elbow high and right low, leave mouth visible")),
}


def _compose(key, index, gesture):
    zh, en = _DIRECTION[key][index]
    intensity = {
        "Normal": ("轻柔", "subtle"), "Busy": ("强烈", "intense"),
        "Text": ("轻柔", "subtle"), "Link": ("轻柔", "subtle"),
        "Move": ("强烈", "intense"), "Alternate": ("强烈", "intense"),
    }.get(key, ("适中", "moderate"))
    return gesture._replace(
        zh=f"半身近景，情绪{intensity[0]}。{gesture.zh}。{zh}。不加其他道具",
        en=f"Medium close-up, {intensity[1]} emotion. {gesture.en}. {en}. No extra props",
    )


POSES = {key: tuple(_compose(key, i, gesture) for i, gesture in enumerate(options))
         for key, options in _GESTURES.items()}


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
