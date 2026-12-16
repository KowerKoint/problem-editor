// スペシャルジャッジの例: 想定出力と同じ値か確かめる（実際は解の正しさを直接検査するのが普通）
#include "yukicoder.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerYukicoderChecker(argc, argv);
    long long expected = ans.readLong();
    long long got = ouf.readLong();
    if (got != expected) quitf(_wa, "expected %lld, found %lld", expected, got);
    quitf(_ok, "%lld", got);
}
