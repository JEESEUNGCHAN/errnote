---
env_tags: [windows, git-bash]
---

## 에러

```
/usr/bin/bash: line 1: pdftoppm: command not found
```

## 원인

PDF를 그림으로 바꾸는 poppler가 설치되어 있지 않음

## 해결

poppler를 설치하지 않고 파이썬 pymupdf로 쪽을 그림으로 저장한다

## 해결 명령

```
python -m pip install pymupdf
```
