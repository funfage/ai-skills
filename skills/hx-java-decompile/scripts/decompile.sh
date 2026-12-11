#!/usr/bin/env bash
# 一键反编译 jar/war/aar/class，纯 Shell 实现，不依赖 Python 和大模型。
# 用法：bash decompile.sh <输入文件> [输出目录]
# 可选：-o 输出目录  -l 只生成索引  --java java路径  --cfr cfr.jar路径

set -eu

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
INPUT=""
OUT=""
LIST_ONLY=0
WITH_DEPS=0
KEEP_UNPACKED=0
JAVA_BIN="${JAVA_HOME:+$JAVA_HOME/bin/java}"
if [ -z "$JAVA_BIN" ]; then
  JAVA_BIN="java"
fi
CFR_JAR="${CFR_JAR:-}"

usage() {
  cat <<'EOF'
用法：bash decompile.sh <输入文件> [输出目录] [选项]

输入：.jar / .war / .aar / .zip / .class
选项：
  -o, --out DIR    输出目录，默认 decompile-output
  -l, --list-only  只解包并生成索引，不反编译
  --java PATH      java 可执行文件
  --cfr PATH       cfr.jar 路径
  --with-deps      解析内嵌依赖，生成 pom.xml、local-repo 和 resources
  --keep-unpacked  保留 unpacked 解包目录
  -h, --help       显示帮助
EOF
}

fail() {
  echo "错误：$*" >&2
  exit 2
}

sanitize_coord() {
  printf '%s' "$1" | sed 's/[^A-Za-z0-9._-]/-/g' | sed 's/--*/-/g' | sed 's/^[.-]*//; s/[.-]*$//'
}

# 输出：jar路径<TAB>groupId<TAB>artifactId<TAB>version<TAB>来源
parse_dependency() {
  jar="$1"
  group=""
  artifact=""
  version=""
  origin=""
  prop=$(unzip -Z1 "$jar" 2>/dev/null | grep -E '^META-INF/maven/[^/]+/[^/]+/pom\.properties$' | head -1 || true)
  if [ -n "$prop" ]; then
    data=$(unzip -p "$jar" "$prop" 2>/dev/null | tr -d '\r' || true)
    group=$(printf '%s\n' "$data" | sed -n 's/^groupId=//p' | head -1)
    artifact=$(printf '%s\n' "$data" | sed -n 's/^artifactId=//p' | head -1)
    version=$(printf '%s\n' "$data" | sed -n 's/^version=//p' | head -1)
    if [ -n "$group" ] && [ -n "$artifact" ] && [ -n "$version" ]; then
      origin="pom.properties"
    fi
  fi
  if [ -z "$origin" ]; then
    manifest=$(unzip -p "$jar" META-INF/MANIFEST.MF 2>/dev/null | tr -d '\r' || true)
    if [ -n "$manifest" ]; then
      bundle=$(printf '%s\n' "$manifest" | sed -n 's/^Bundle-SymbolicName: *//p' | head -1 | cut -d';' -f1)
      bundle_version=$(printf '%s\n' "$manifest" | sed -n 's/^Bundle-Version: *//p' | head -1)
      title=$(printf '%s\n' "$manifest" | sed -n 's/^Implementation-Title: *//p' | head -1)
      impl_version=$(printf '%s\n' "$manifest" | sed -n 's/^Implementation-Version: *//p' | head -1)
      if [ -n "$bundle" ]; then
        artifact="$bundle"
        version="$bundle_version"
      else
        artifact="$title"
        version="$impl_version"
      fi
      if [ -n "$artifact" ] && [ -n "$version" ]; then
        group="local"
        origin="manifest"
      fi
    fi
  fi
  if [ -z "$origin" ]; then
    stem=$(basename "$jar")
    stem=${stem%.jar}
    version=$(printf '%s' "$stem" | sed -E 's/^.*-([0-9][^-]*(-[A-Za-z0-9.]+)*)$/\1/')
    artifact=$(printf '%s' "$stem" | sed -E 's/-[0-9][^-]*(-[A-Za-z0-9.]+)*$//')
    if [ "$version" = "$stem" ]; then
      version="0"
      artifact="$stem"
    fi
    group="local"
    origin="filename"
  fi
  group=$(sanitize_coord "${group:-local}")
  artifact=$(sanitize_coord "${artifact:-dependency}")
  version=$(sanitize_coord "${version:-0}")
  printf '%s\t%s\t%s\t%s\t%s\n' "$jar" "$group" "$artifact" "$version" "$origin"
}

strip_lombok_tree() {
  directory="$1"
  count=0
  while IFS= read -r file; do
    if grep -q '^import lombok' "$file" 2>/dev/null; then
      names=$(sed -n 's/^import lombok\.\([A-Za-z0-9_$]*\);.*/\1/p' "$file")
      tmp="$file.tmp"
      sed '/^import lombok\./d' "$file" > "$tmp"
      for name in $names; do
        sed -E "s/@${name}(\([^)]*\))?([^A-Za-z0-9_$]|$)/\2/g" "$tmp" > "$tmp.2" && mv "$tmp.2" "$tmp"
      done
      mv "$tmp" "$file"
      count=$((count + 1))
    fi
  done < <(find "$directory" -name '*.java' 2>/dev/null)
  echo "$count"
}

# 解析参数
while [ $# -gt 0 ]; do
  case "$1" in
    -o|--out)
      [ $# -ge 2 ] || fail "$1 缺少参数"
      OUT="$2"
      shift 2
      ;;
    -l|--list-only)
      LIST_ONLY=1
      shift
      ;;
    --java)
      [ $# -ge 2 ] || fail "--java 缺少参数"
      JAVA_BIN="$2"
      shift 2
      ;;
    --cfr)
      [ $# -ge 2 ] || fail "--cfr 缺少参数"
      CFR_JAR="$2"
      shift 2
      ;;
    --with-deps)
      WITH_DEPS=1
      shift
      ;;
    --keep-unpacked)
      KEEP_UNPACKED=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      fail "未知选项：$1"
      ;;
    *)
      if [ -z "$INPUT" ]; then
        INPUT="$1"
      elif [ -z "$OUT" ]; then
        OUT="$1"
      else
        fail "多余的参数：$1"
      fi
      shift
      ;;
  esac
done

[ -n "$INPUT" ] || { usage; exit 2; }
[ -f "$INPUT" ] || fail "输入文件不存在：$INPUT"
[ -n "$OUT" ] || OUT="decompile-output"

case "$INPUT" in
  *.jar|*.war|*.ear|*.aar|*.zip|*.class) ;;
  *) fail "不支持的文件类型：$INPUT（仅支持 jar/war/ear/aar/zip/class）" ;;
esac

# 定位 java
if ! command -v "$JAVA_BIN" >/dev/null 2>&1; then
  fail "找不到 java，请安装 JDK/JRE，或用 --java 指定路径"
fi

# 定位 cfr.jar：参数 > 环境变量 > 技能内置 > ~/.cfr
if [ -z "$CFR_JAR" ] && [ -f "$SCRIPT_DIR/../vendor/cfr.jar" ]; then
  CFR_JAR="$SCRIPT_DIR/../vendor/cfr.jar"
fi
if [ -z "$CFR_JAR" ] && [ -f "$HOME/.cfr/cfr.jar" ]; then
  CFR_JAR="$HOME/.cfr/cfr.jar"
fi
if [ "$LIST_ONLY" -eq 0 ]; then
  [ -n "$CFR_JAR" ] || fail "找不到 cfr.jar，请用 --cfr 指定，或放到 ~/.cfr/cfr.jar"
  [ -f "$CFR_JAR" ] || fail "cfr.jar 不存在：$CFR_JAR"
fi

mkdir -p "$OUT"
UNPACKED="$OUT/unpacked"
SOURCES="$OUT/sources"
rm -rf "$UNPACKED" "$SOURCES"
mkdir -p "$UNPACKED"

INPUT_NAME=$(basename "$INPUT")
FORM="普通 jar"
SRC=""
CFR_INPUT="$INPUT"
CLASS_COUNT=0
LIB_COUNT=0
MAIN_CLASS=""
START_CLASS=""
MANIFEST=""

# 解包
if [ "${INPUT##*.}" = "class" ]; then
  FORM="单个 class"
  SRC="$INPUT"
  CLASS_COUNT=1
else
  if command -v unzip >/dev/null 2>&1; then
    unzip -q -o "$INPUT" -d "$UNPACKED" >/dev/null 2>&1 || fail "解包失败，文件可能不是有效的 zip/jar：$INPUT"
  else
    (cd "$UNPACKED" && jar xf "$INPUT") >/dev/null 2>&1 || fail "解包失败，且系统没有 unzip"
  fi
  MANIFEST="$UNPACKED/META-INF/MANIFEST.MF"
  if [ -d "$UNPACKED/BOOT-INF/classes" ]; then
    FORM="Spring Boot fat jar"
    SRC="$UNPACKED/BOOT-INF/classes"
    if [ -d "$UNPACKED/BOOT-INF/lib" ]; then
      LIB_COUNT=$(find "$UNPACKED/BOOT-INF/lib" -name '*.jar' | wc -l | tr -d ' ')
    fi
  elif [ -d "$UNPACKED/WEB-INF/classes" ]; then
    FORM="war"
    SRC="$UNPACKED/WEB-INF/classes"
    if [ -d "$UNPACKED/WEB-INF/lib" ]; then
      LIB_COUNT=$(find "$UNPACKED/WEB-INF/lib" -name '*.jar' | wc -l | tr -d ' ')
    fi
  elif [ -f "$UNPACKED/classes.jar" ]; then
    FORM="aar"
    mkdir -p "$UNPACKED/classes"
    unzip -q -o "$UNPACKED/classes.jar" -d "$UNPACKED/classes" >/dev/null 2>&1 || fail "aar 内的 classes.jar 解包失败"
    SRC="$UNPACKED/classes"
    CFR_INPUT="$UNPACKED/classes.jar"
  else
    SRC="$UNPACKED"
  fi
  CLASS_COUNT=$(find "$SRC" -name '*.class' 2>/dev/null | wc -l | tr -d ' ')
fi

# CFR 不能直接读目录，fat jar/war 先打成临时 jar 再反编译
if [ "$FORM" = "Spring Boot fat jar" ] || [ "$FORM" = "war" ]; then
  BUNDLE="$(cd "$OUT" && pwd)/classes-bundle.jar"
  rm -f "$BUNDLE"
  if (cd "$SRC" && jar cf "$BUNDLE" .) >/dev/null 2>&1; then
    CFR_INPUT="$BUNDLE"
  else
    fail "打包 $SRC 失败，无法调用 CFR"
  fi
fi

DEP_FILE="$OUT/dependencies.tsv"
EXTRA_ARGS=""
if [ "$WITH_DEPS" -eq 1 ]; then
  : > "$DEP_FILE"
  : > "$DEP_FILE.raw"
  for libdir in "$UNPACKED/BOOT-INF/lib" "$UNPACKED/WEB-INF/lib"; do
    [ -d "$libdir" ] || continue
    find "$libdir" -maxdepth 1 -name '*.jar' -print | LC_ALL=C sort | while IFS= read -r jar; do
      parse_dependency "$jar"
    done >> "$DEP_FILE.raw"
  done
  awk -F'\t' '!seen[$2 FS $3 FS $4]++' "$DEP_FILE.raw" > "$DEP_FILE"
  rm -f "$DEP_FILE.raw"
  if [ -s "$DEP_FILE" ]; then
    EXTRA_ARGS=$(cut -f1 "$DEP_FILE" | paste -sd ':' -)
  fi
fi

# 类清单
CLASSES_FILE="$OUT/classes.txt"
if [ "${INPUT##*.}" = "class" ]; then
  basename "$INPUT" .class | sed 's|/|.|g' > "$CLASSES_FILE"
else
  (cd "$SRC" && find . -name '*.class' | sed 's|^\./||; s|\.class$||; s|/|.|g' | LC_ALL=C sort) > "$CLASSES_FILE"
fi

# manifest 信息
if [ -n "$MANIFEST" ] && [ -f "$MANIFEST" ]; then
  MAIN_CLASS=$(grep -i '^Main-Class:' "$MANIFEST" | head -1 | sed 's/^[^:]*:[[:space:]]*//' | tr -d '\r' || true)
  START_CLASS=$(grep -i '^Start-Class:' "$MANIFEST" | head -1 | sed 's/^[^:]*:[[:space:]]*//' | tr -d '\r' || true)
fi

# 字节码版本
BYTECODE="未知"
JAVA_RELEASE=17
if [ "$CLASS_COUNT" -gt 0 ]; then
  FIRST_CLASS=""
  if [ "${INPUT##*.}" = "class" ]; then
    FIRST_CLASS="$INPUT"
  else
    FIRST_CLASS=$(find "$SRC" -name '*.class' -print -quit 2>/dev/null)
  fi
  if [ -n "$FIRST_CLASS" ] && command -v od >/dev/null 2>&1; then
    MAJOR=$(od -An -t u1 -j 6 -N 2 "$FIRST_CLASS" 2>/dev/null | awk 'NR == 1 { print $1 * 256 + $2 }' || true)
    case "$MAJOR" in
      ''|*[!0-9]*) MAJOR=0 ;;
    esac
    case "$MAJOR" in
      45) BYTECODE="1.1（major 45）" ;;
      46) BYTECODE="1.2（major 46）" ;;
      47) BYTECODE="1.3（major 47）" ;;
      48) BYTECODE="1.4（major 48）" ;;
      49) BYTECODE="5（major 49）" ;;
      50) BYTECODE="6（major 50）" ;;
      51) BYTECODE="7（major 51）" ;;
      52) BYTECODE="8（major 52）" ;;
      53) BYTECODE="9（major 53）" ;;
      54) BYTECODE="10（major 54）" ;;
      55) BYTECODE="11（major 55）" ;;
      56) BYTECODE="12（major 56）" ;;
      57) BYTECODE="13（major 57）" ;;
      58) BYTECODE="14（major 58）" ;;
      59) BYTECODE="15（major 59）" ;;
      60) BYTECODE="16（major 60）" ;;
      61) BYTECODE="17（major 61）" ;;
      62) BYTECODE="18（major 62）" ;;
      63) BYTECODE="19（major 63）" ;;
      64) BYTECODE="20（major 64）" ;;
      65) BYTECODE="21（major 65）" ;;
      *) BYTECODE="major $MAJOR" ;;
    esac
    if [ "${MAJOR:-0}" -gt 0 ]; then
      JAVA_RELEASE=$((MAJOR - 44))
      [ "$JAVA_RELEASE" -ge 8 ] || JAVA_RELEASE=8
    fi
  fi
fi

# 混淆提示
OBFUSCATION="无异常"
if [ "$CLASS_COUNT" -ge 10 ]; then
  SHORT_COUNT=$(awk -F. '{ name = $NF; if (length(name) <= 2) count++ } END { print count + 0 }' "$CLASSES_FILE")
  OBFUSCATION=$(awk -v short="$SHORT_COUNT" -v total="$CLASS_COUNT" 'BEGIN {
    ratio = total > 0 ? short / total : 0;
    if (ratio > 0.3) printf "疑似混淆：短类名 %d/%d（%.0f%%）", short, total, ratio * 100;
    else printf "未发现明显混淆（短类名 %d/%d）", short, total;
  }')
fi

# 入口候选
ENTRY_FILE="$OUT/entry-candidates.txt"
: > "$ENTRY_FILE"
if [ -n "$MAIN_CLASS" ]; then echo "$MAIN_CLASS" >> "$ENTRY_FILE"; fi
if [ -n "$START_CLASS" ]; then echo "$START_CLASS" >> "$ENTRY_FILE"; fi
if [ "$CLASS_COUNT" -gt 0 ]; then
  grep -E '(Application|Controller|Servlet|Filter|Listener|Handler|main)$' "$CLASSES_FILE" 2>/dev/null | head -20 >> "$ENTRY_FILE" || true
fi
if [ -s "$ENTRY_FILE" ]; then
  awk '!seen[$0]++' "$ENTRY_FILE" > "$ENTRY_FILE.tmp" && mv "$ENTRY_FILE.tmp" "$ENTRY_FILE"
fi

JAVA_COUNT=0
if [ "$LIST_ONLY" -eq 0 ] && [ "$CLASS_COUNT" -gt 0 ]; then
  echo "正在反编译：$INPUT"
  mkdir -p "$SOURCES"
  set +e
  if [ -n "$EXTRA_ARGS" ]; then
    "$JAVA_BIN" -jar "$CFR_JAR" "$CFR_INPUT" \
      --outputdir "$SOURCES" \
      --silent true \
      --comments false \
      --usenametable true \
      --collectioniter true \
      --stringbuilder true \
      --tryresources true \
      --decodestringswitch true \
      --decodeenumswitch true \
      --innerclasses true \
      --renameillegalidents true \
      --extraclasspath "$EXTRA_ARGS" > "$OUT/decompile.log" 2>&1
  else
    "$JAVA_BIN" -jar "$CFR_JAR" "$CFR_INPUT" \
      --outputdir "$SOURCES" \
      --silent true \
      --comments false \
      --usenametable true \
      --collectioniter true \
      --stringbuilder true \
      --tryresources true \
      --decodestringswitch true \
      --decodeenumswitch true \
      --innerclasses true \
      --renameillegalidents true > "$OUT/decompile.log" 2>&1
  fi
  CFR_EXIT=$?
  set -e
  JAVA_COUNT=$(find "$SOURCES" -name '*.java' 2>/dev/null | wc -l | tr -d ' ')
  if [ "$JAVA_COUNT" -eq 0 ]; then
    echo "警告：没有产出 Java 源码，可能被加固，或 class 版本高于当前 JDK" >&2
  elif [ "$CFR_EXIT" -ne 0 ]; then
    echo "警告：CFR 返回码 $CFR_EXIT，部分类可能还原失败，详见 $OUT/decompile.log" >&2
  fi
fi

POM_PATH=""
DEP_COUNT=0
LOMBOK_COUNT=0
RESOURCE_COUNT=0
if [ "$WITH_DEPS" -eq 1 ]; then
  DEP_COUNT=$(wc -l < "$DEP_FILE" | tr -d ' ')
  REPO="$OUT/local-repo"
  mkdir -p "$REPO"
  while IFS="$(printf '\t')" read -r jar group artifact version origin; do
    target="$REPO/$(printf '%s' "$group" | tr '.' '/')/$artifact/$version"
    mkdir -p "$target"
    cp "$jar" "$target/$artifact-$version.jar"
    {
      echo '<?xml version="1.0" encoding="UTF-8"?>'
      echo '<project xmlns="http://maven.apache.org/POM/4.0.0">'
      echo '  <modelVersion>4.0.0</modelVersion>'
      echo "  <groupId>$group</groupId>"
      echo "  <artifactId>$artifact</artifactId>"
      echo "  <version>$version</version>"
      echo '  <packaging>jar</packaging>'
      echo '</project>'
    } > "$target/$artifact-$version.pom"
  done < "$DEP_FILE"

  ARTIFACT=$(sanitize_coord "$(basename "$INPUT")")
  ARTIFACT=${ARTIFACT%.jar}
  [ -n "$ARTIFACT" ] || ARTIFACT="app"
  POM_PATH="$OUT/pom.xml"
  {
    echo '<?xml version="1.0" encoding="UTF-8"?>'
    echo '<project xmlns="http://maven.apache.org/POM/4.0.0">'
    echo '  <modelVersion>4.0.0</modelVersion>'
    echo '  <groupId>decompiled</groupId>'
    echo "  <artifactId>$ARTIFACT</artifactId>"
    echo '  <version>1.0.0</version>'
    echo '  <packaging>jar</packaging>'
    echo '  <properties>'
    echo "    <maven.compiler.release>${JAVA_RELEASE:-17}</maven.compiler.release>"
    echo '    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>'
    echo '  </properties>'
    echo '  <repositories>'
    echo '    <repository>'
    echo '      <id>local-deps</id>'
    echo '      <url>file://${project.basedir}/local-repo</url>'
    echo '    </repository>'
    echo '  </repositories>'
    if [ "$DEP_COUNT" -gt 0 ]; then
      echo '  <dependencies>'
      while IFS="$(printf '\t')" read -r jar group artifact version origin; do
        echo '    <dependency>'
        echo "      <groupId>$group</groupId>"
        echo "      <artifactId>$artifact</artifactId>"
        echo "      <version>$version</version>"
        echo '    </dependency>'
      done < "$DEP_FILE"
      echo '  </dependencies>'
    fi
    echo '  <build>'
    echo '    <sourceDirectory>sources</sourceDirectory>'
    echo '    <resources>'
    echo '      <resource>'
    echo '        <directory>resources</directory>'
    echo '      </resource>'
    echo '    </resources>'
    echo '  </build>'
    echo '</project>'
  } > "$POM_PATH"

  {
    echo '#!/usr/bin/env bash'
    echo '# 可选：把依赖安装到本机 ~/.m2，方便 IDE 直接识别'
    echo 'set -eu'
    echo ''
    while IFS="$(printf '\t')" read -r jar group artifact version origin; do
      echo "mvn install:install-file -Dfile=\"local-repo/$(printf '%s' "$group" | tr '.' '/')/$artifact/$version/$artifact-$version.jar\" -DgroupId=$group -DartifactId=$artifact -Dversion=$version -Dpackaging=jar -DgeneratePom=true"
    done < "$DEP_FILE"
    echo ''
    echo 'echo "本地依赖安装完成"'
  } > "$OUT/install-to-m2.sh"
  chmod +x "$OUT/install-to-m2.sh"

  if [ -d "$SRC" ] && [ "$FORM" != "aar" ] && [ "$FORM" != "单个 class" ]; then
    mkdir -p "$OUT/resources"
    if command -v rsync >/dev/null 2>&1; then
      rsync -a \
        --exclude '*.class' --exclude 'META-INF/MANIFEST.MF' \
        --exclude '*.SF' --exclude '*.RSA' --exclude '*.DSA' \
        "$SRC/" "$OUT/resources/"
      RESOURCE_COUNT=$(find "$OUT/resources" -type f | wc -l | tr -d ' ')
    else
      echo "警告：没有 rsync，跳过资源复制" >&2
    fi
  fi
  LOMBOK_COUNT=$(strip_lombok_tree "$SOURCES")
fi

# 生成索引
INDEX="$OUT/INDEX.md"
{
  echo "# $INPUT_NAME 反编译索引"
  echo ""
  echo "- 输入：$INPUT"
  echo "- 形态：$FORM"
  echo "- 业务类数：$CLASS_COUNT"
  echo "- 还原 Java 文件：$JAVA_COUNT"
  echo "- 字节码版本：$BYTECODE"
  echo "- Main-Class：${MAIN_CLASS:-（未声明）}"
  echo "- Start-Class：${START_CLASS:-（未声明）}"
  echo "- 内嵌依赖 jar：$LIB_COUNT"
  echo "- 混淆提示：$OBFUSCATION"
  if [ -n "$POM_PATH" ]; then
    echo "- Maven 工程：pom.xml（$DEP_COUNT 个依赖，本地仓库 local-repo/，资源 $RESOURCE_COUNT 个）"
  fi
  echo ""
  echo "## 入口候选"
  echo ""
  if [ -s "$ENTRY_FILE" ]; then
    sed 's/^/- /' "$ENTRY_FILE"
  else
    echo "- 未发现明显入口"
  fi
  echo ""
  echo "## 顶层包"
  echo ""
  if [ "$CLASS_COUNT" -gt 0 ]; then
    awk -F. '{ if (NF >= 2) print $1"."$2; else print $1 }' "$CLASSES_FILE" \
      | LC_ALL=C sort | uniq -c | LC_ALL=C sort -rn | head -15 \
      | awk '{ printf "- %s（%s 个类）\n", $2, $1 }'
  else
    echo "- 无"
  fi
} > "$INDEX"

if [ "$KEEP_UNPACKED" -eq 0 ]; then
  rm -rf "$UNPACKED"
  rm -f "$OUT/classes-bundle.jar"
fi

echo "完成"
echo "索引：$INDEX"
echo "类清单：$CLASSES_FILE"
if [ "$LIST_ONLY" -eq 0 ] && [ "$JAVA_COUNT" -gt 0 ]; then
  echo "源码：$SOURCES"
fi
if [ -n "$POM_PATH" ]; then
  echo "Maven 工程：${POM_PATH}（依赖 ${DEP_COUNT} 个，资源 ${RESOURCE_COUNT} 个，Lombok 清理 ${LOMBOK_COUNT} 个文件）"
fi
