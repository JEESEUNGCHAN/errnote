---
env_tags: [ssh, aws]
---

## 에러

```
WARNING: UNPROTECTED PRIVATE KEY FILE!
Permissions 0644 for 'key.pem' are too open.
Load key "key.pem": bad permissions
```

## 원인

키 파일을 다른 사용자도 읽을 수 있으면 ssh가 그 키를 쓰지 않음

## 해결

키 파일을 나만 읽을 수 있게 바꾼다. 리눅스·맥은 chmod 400, Windows는 icacls로 상속을 끄고 내 계정에 읽기만 준다

## 해결 명령

```
chmod 400 key.pem
icacls key.pem /inheritance:r /grant:r "$($env:USERNAME):R"
```
