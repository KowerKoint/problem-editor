// pe が problem.toml の eps から生成する checker。手で編集しない。
// トークンごとに比べる。想定出力のトークンが数なら、絶対誤差か相対誤差のどちらかが EPS 以下なら正解。
// 数でなければ完全一致で比べる。
#include "yukicoder.h"
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <string>

constexpr double EPS = {{EPS}};

static bool parse_double(const std::string& s, double& v) {
    if (s.empty()) return false;
    char* end = nullptr;
    errno = 0;
    v = std::strtod(s.c_str(), &end);
    return errno == 0 && end == s.c_str() + s.size() && std::isfinite(v);
}

int main(int argc, char* argv[]) {
    registerYukicoderChecker(argc, argv);
    int n = 0;
    while (!ans.seekEof()) {
        std::string expected = ans.readToken();
        n++;
        if (ouf.seekEof()) quitf(_wa, "token %d is missing (expected %s)", n, compress(expected).c_str());
        std::string got = ouf.readToken();
        double ev, gv;
        if (parse_double(expected, ev)) {
            if (!parse_double(got, gv)) quitf(_wa, "token %d: expected a number, found %s", n, compress(got).c_str());
            if (!doubleCompare(ev, gv, EPS))
                quitf(_wa, "token %d: expected %.12g, found %.12g (error %.3g)", n, ev, gv, std::fabs(ev - gv));
        } else if (expected != got) {
            quitf(_wa, "token %d: expected %s, found %s", n, compress(expected).c_str(), compress(got).c_str());
        }
    }
    if (!ouf.seekEof()) quitf(_wa, "extra output after %d tokens", n);
    quitf(_ok, "%d tokens", n);
}
