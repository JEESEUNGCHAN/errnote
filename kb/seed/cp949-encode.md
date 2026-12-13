---
env_tags: [windows, python]
---

## 에러

```
UnicodeEncodeError: 'cp949' codec can't encode character '\U0001f3a7' in position 10: illegal multibyte sequence
```

## 원인

Windows 한국어 환경에서 파이썬이 화면에 쓰는 기본 글자 방식이 cp949라 이모지나 특수문자를 출력하지 못함

## 해결

출력 방식을 UTF-8로 바꿔 실행한다. 명령 앞에 PYTHONIOENCODING=utf-8을 붙이거나 python -X utf8로 실행한다. 글자를 지우지 않는다

## 해결 명령

```
PYTHONIOENCODING=utf-8 python 스크립트.py
```
