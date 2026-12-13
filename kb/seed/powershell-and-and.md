---
env_tags: [windows, powershell]
---

## 에러

```
The token '&&' is not a valid statement separator in this version.

'&&' 토큰은 이 버전에서 올바른 문 구분 기호가 아닙니다.
```

## 원인

Windows에 기본으로 있는 PowerShell 5.1은 &&를 지원하지 않음

## 해결

앞 명령이 성공했을 때만 이어서 실행하려면 "명령1; if ($?) { 명령2 }"로 쓰거나 Git Bash에서 실행한다
