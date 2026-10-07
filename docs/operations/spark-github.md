# 데스크톱 개발 / Spark 실행

- 저장소: https://github.com/KWH9788/dev-agent-local-llm (비공개)
- 데스크톱: `C:\Users\김우현\Documents\ChatGPT\dev-agent-local-llm`
- Spark: `data@100.120.80.79:/home/data/dev-agent-local-llm`
- 기본 브랜치: `main`

데스크톱에서 수정하고 GitHub에 push한 뒤 Spark에서 pull하여 실행하는 방식입니다. 저장만으로 자동 반영되지는 않습니다. 이전 Mutagen 세션과 자동 시작은 해제했습니다.

## 작업 흐름

데스크톱의 프로젝트 폴더에서:

```powershell
git status
git add README.md backend frontend configs docs infra scripts tests evals .gitignore
git diff --cached
git commit -m "Describe the change"
git push origin main
```

변경 내용을 확인한 후 필요한 파일만 커밋합니다. `.env`, 실행 데이터, 모델 파일, 가상환경 등은 기존 `.gitignore`에 따라 제외됩니다.

Spark에서:

```bash
cd /home/data/dev-agent-local-llm
git status --short
git pull --ff-only origin main
```

이후 해당 프로젝트의 실행 명령으로 재시작합니다. 현재 저장소는 초기 설계와 디렉터리 구조이며 실행 코드·의존성·서버 시작 명령은 아직 구현되지 않았습니다.

Spark는 전용 읽기 전용 deploy key `/home/data/.ssh/dev-agent-github`를 사용합니다. 개인키는 장비에만 있으며 저장소에 넣지 않습니다. 이 키로 push할 수는 없습니다. Spark의 소스 수정은 pull과 충돌할 수 있으므로 개발 변경은 데스크톱에서 수행합니다.

## Windows 폴더 보호

Windows의 제어된 폴더 액세스가 Git 쓰기를 막으면 Windows 보안의 ‘제어된 폴더 액세스를 통해 앱 허용’에 `C:\Program Files\Git\mingw64\bin\git.exe`를 추가합니다. 폴더 보호 전체를 끌 필요는 없습니다.
