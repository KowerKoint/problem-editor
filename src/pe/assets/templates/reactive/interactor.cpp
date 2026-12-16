// リアクティブの例: 隠された整数 x（1 以上 N 以下）を、Q_MAX 回以内の質問で当てる。
//   入力ファイル: N x
//   提出 → judge: "? y"  → judge は x < y なら "<"、x > y なら ">"、等しければ "=" を返す
//   提出 → judge: "! y"  で答える
#include "yukicoder.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerYukicoderInteractor(argc, argv);
    long long n = inf.readLong();
    long long x = inf.readLong();
    cout << n << endl;
    for (int q = 0; q <= Q_MAX; q++) {
        string type = ouf.readToken("[?!]");
        long long y = ouf.readLong(1, n, "y");
        if (type == "!") {
            if (y != x) quitf(_wa, "wrong answer: expected %lld, found %lld", x, y);
            quitf(_ok, "%d queries", q);
        }
        if (q == Q_MAX) quitf(_wa, "too many queries");
        cout << (x < y ? "<" : x > y ? ">" : "=") << endl;
    }
}
