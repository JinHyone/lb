"""Keyword-only filters. Never used for valid-chat or XP counting."""
import re
import unicodedata
from functools import lru_cache

STOP=set('그냥 진짜 너무 정말 근데 그리고 그래서 아니 이거 저거 그거 하는 있는 없는 오늘 내일 어제 제가 저는 우리 너희 모두 지금 여기 저기 안녕 http https www com 뭐해 뭐야 어떻게 감사합니다 안녕하세요 그러니까 그렇구나 맞아 맞아요 네네 일단 약간 뭔가 정도 생각 사람 경우 사실 이번 다음 때문 관련 대한 통해 같이 다시 계속 완전 역시'.split())
# Conversational fillers, pronouns, demonstratives and common reactions.
STOP.update("""나도 내가 나는 나를 나랑 나한테 나에게 나만 나부터 너도 네가 니가 너가 너는 너를 너랑 너한테 너에게 너만 저도 저희 저희는 저희가 우리도 우리가 우리는 우리들 너희들 다들 다같이 각자 서로 누구 누가 누구도 누구나 아무나 아무도 아무것 아무거나 아무튼 어쨌든 하여튼 어차피 그래 그럼 그러면 그렇지 그렇네 그렇다 그런 그런거 그렇게 그랬어 그랬구나 이렇다 이런 이런거 이렇게 저런 저렇게 어떤 어느 무슨 뭐가 뭐를 뭐든 뭐라도 뭔데 뭘까 뭘로 뭔지 뭔가 이제 이제는 이미 아직 아직도 방금 아까 나중에 먼저 바로 그냥 좀더 조금 조금씩 많이 거의 항상 가끔 자꾸 또다시 한번 한참 잠깐 잠시 결국 대충 혹시 만약 아마 아마도 물론 특히 오히려 별로 딱히 차라리 도대체 대체 아무리 정말로 진짜로 너무나 엄청 엄청나게 되게 상당히 굉장히 제일 가장 더더욱 어어 응응 아니야 아니에요 아냐 아님 아닌데 맞네 맞지 맞음 맞습니다 알겠어 알았어 몰라 모르겠어 모르겠다 알아 알지 알겠네 괜찮아 괜찮네 좋아 좋네 좋겠다 싫어 됐어 됐다 된다 되네 되지 있어 없어 있음 없음 있네 없네 있는데 없는데 한다 했다 하고 하면 해서 하네 하지 하자 해요 해줘 해봐 해도 하는거 한거 할거 될거 그런듯 그런가 그런지 그런건 이런건 저런건 그니까 그러게 그러네 그러지 그러고 그러다 그러던 그치 그쵸 그죠 글쎄 뭐지 뭐임 왜요 왜냐면 어쩌면 어쩌라고 어떡해 어때 어떠냐 어쩌지 등등 기타 이상 이하 이외 만큼 대로 정도 것들 거기 이것 저것 그것 여기서 거기서 저기서 이쪽 저쪽 그쪽 이분 저분 그분 이게 그게 저게 이건 그건 저건 이걸 그걸 저걸 이거는 그거는 저거는 ㅋㅋㅋ ㅎㅎㅎ lol lmao yeah yep nope okay ok thanks thank hello hi btw the and you your this that just really very also then now there here what why how are was were have has had with from for not but can will would could should""".split())


# Analysis-only filtering. Raw messages and chat/XP totals remain unchanged.
STOP.update("""아 그렇습니다 그렇습니다만 그렇잖아 그렇잖아요 그렇고 그렇지만 그러면은 그랬다 그랬지 그랬네 그랬어요 그래요 그래도 그래야 그래가지고 그렇다면 그렇다고 그렇지요 그랬는데 이러다 이러면 이러니까 이러고 저러고 아무튼간에 아무래도 아무튼요 하긴 하긴해 맞아맞아 맞아요 맞네 맞다 맞지맞지 알았어요 알겠어요 알겠습니다 모르겠어요 감사해 감사합니다 고마워 고마워요 고맙습니다 죄송합니다 미안해 미안합니다 수고 수고해 수고했어 수고하세요 안녕히 잘자 잘자요 굿밤 굿모닝 안뇽 하이 바이 넵 넹 네에 네엡 오케이 오키 오키도키 헐헐 우와 와우 대박 헐 진심 레알 ㄹㅇ ㅇㅇ ㅇㅋ ㄱㄱ ㅊㅋ ㅋㅋ ㅎㅎ ㅠㅠ ㅜㅜ""".split())
# Remove conversational forms before and after morphological normalization.
_FILLER_PATTERN = re.compile(r'^(?:[ㅋㅎㅠㅜㅡㅇ]+|(?:아|어|오|와|음|흠|응|네|넹|넵|예|ㅇ|ㅋ|ㅎ){2,}|(?:ha|he|lol|lmao)+)$', re.I)
_REACTION = re.compile(r'^(?:그러|그랬|그렇|이러|저러|맞았|맞는|맞을|알겠|알았|모르겠|괜찮|감사합|고마워|죄송합|미안하|수고했|수고하)(?:다|어|어어|어요|아요|네요|네|지|죠|군|구나|습니다|는데|지만|다고|나|요|해|했어|했다|해요|했어요)?$')
_PARTICLES = re.compile(r'(?:으로부터|에게서는|에서는|으로는|에게는|이라는|이라고|이랑은|이라도|까지는|부터는|에는|에서|에게|한테|까지|부터|으로|처럼|보다|인데|이랑|하고|은|는|이|가|을|를|에|도|와|과|랑|로)$')

# Keyword analysis excludes standalone greetings and reactions.
STOP.update("""헐 대박 우와 와우 굿밤 굿모닝 안뇽 하이 바이 잘자 잘자요 감사해 고마워 고마워요 고맙습니다 죄송합니다 미안해 미안합니다 수고하세요 수고했어 좋네 좋겠다 싫어 괜찮아 괜찮네 알겠어 알았어 모르겠어 맞네 맞지 오케이 넵 오키""".split())

STOP.update({"emoji", "emoticon", "sticker", "이모지", "이모티콘", "스티커"})

# Conversational reactions and generic actions, used only for keyword reports.
STOP.update("""미친 미쳤어 미쳤다 미쳤네 미친듯이 미친듯 미쳐 미치겠어 세상에 맙소사 개웃겨
인정 인정해 아니 아냐 아닌데 됐어 됐다 이해했어 오케이
말해 말하면 말했어 말하는 물어봐 물어봤어 하자 해봐 해줘 했어 하는데 했는데 하면 할게 해요
뭐야 뭐임 뭔데 왜요 어때 어떻게 뭐지 여러분 얘들아 친구들 사람들""".split())

# Generic nouns are useful in a few established topic phrases.
CONTEXT_PHRASES = (
    "대답 속도", "대답 방식", "대답 내용", "답변 속도", "답변 내용",
    "질문 내용", "질문 의도", "질문 방식", "이해 능력", "내용 이해",
    "생각 정리", "시간 여행", "시간 관리",
)
CONTEXT_WORDS = frozenset(w for phrase in CONTEXT_PHRASES for w in phrase.split()
                          if w in {"대답", "답변", "질문", "이해", "생각", "시간"})


def contextual_keywords(text):
    result = set()
    for phrase in CONTEXT_PHRASES:
        pattern = r"(?<![가-힣A-Za-z])" + r"\s+".join(map(re.escape, phrase.split())) + r"(?=$|[\s,.!?]|[은는이가을를에도])"
        if re.search(pattern, text):
            result.add(phrase)
    return result


def _noise(word):
    w=unicodedata.normalize('NFKC',word).lower().strip()
    return not w or w in STOP or w in CONTEXT_WORDS or bool(_FILLER_PATTERN.fullmatch(w) or _REACTION.fullmatch(w))

def _fallback_tokens(text):
    words=[]
    for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}',text):
        w=w.lower()
        if _noise(w): continue
        m=_PARTICLES.search(w)
        if m and m.start()>=2:
            w=w[:m.start()]
        if not _noise(w): words.append(w)
    return words

def _clean(text):
    text=unicodedata.normalize('NFKC',text or '').strip()
    if text.startswith('/'): return ''
    text=re.sub(r'https?://\S+|www\.\S+|\S+@\S+|@\S+|\d[\d\s-]{5,}', ' ',text, flags=re.I)
    text=re.sub(r'[ㄱ-ㅎㅏ-ㅣᄀ-ᇿ]+', ' ',text)
    return text.strip()

def is_topic_message(text):
    """Exclude filler-only messages from keyword analysis denominators."""
    clean=_clean(text)
    if contextual_keywords(clean): return True
    tokens=re.findall(r'[가-힣]+|[A-Za-z]+',clean)
    for token in tokens:
        if _noise(token): continue
        normalized=token.lower()
        match=_PARTICLES.search(normalized)
        if match and match.start()>=2: normalized=normalized[:match.start()]
        if len(normalized)>=2 and not _noise(normalized):
            return True
    return False



@lru_cache(maxsize=8)
def _name_call_pattern(names):
    valid = sorted({n for n in names if re.fullmatch(r'[가-힣A-Za-z0-9]{2,20}', n)},
                   key=lambda n: (-len(n), n))
    if not valid:
        return None
    alternatives = "|".join(re.escape(n) for n in valid)
    return re.compile(r"(?<![가-힣A-Za-z0-9])(" + alternatives +
                      r")[‘'’]?(?:아|야|님)[‘'’]?(?=$|[\s,!.?~])", re.I)


def extract_name_calls(text, names=()):
    """Preserve known names and remove their attached vocative suffixes."""
    pattern = _name_call_pattern(tuple(names))
    if pattern is None:
        return text, set()
    found = set()
    def replace(match):
        name = match.group(1)
        found.add(name.lower())
        return name
    return pattern.sub(replace, text), found


@lru_cache(maxsize=8)
def _standalone_name_pattern(names):
    valid = sorted({n for n in names if re.fullmatch(r'[가-힣A-Za-z0-9]{2,20}', n)},
                   key=lambda n: (-len(n), n))
    if not valid:
        return None
    return re.compile(r"(?<![가-힣A-Za-z0-9])(" + "|".join(map(re.escape, valid)) +
                      r")(?=$|[\s,!.?~])", re.I)


def standalone_names(text, names=()):
    pattern = _standalone_name_pattern(tuple(names))
    return {m.group(1).lower() for m in pattern.finditer(text)} if pattern else set()
