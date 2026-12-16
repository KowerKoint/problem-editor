// 嘘解の例: 小さい方から順に聞くので質問回数が足りない
#include <bits/stdc++.h>
using namespace std;

int main() {
    long long n;
    cin >> n;
    for (long long y = 1; y <= n; y++) {
        cout << "? " << y << endl;
        string r;
        // judge が先に終了したら（質問回数オーバーなど）すぐ終わる。
        // yukicoder では終了した judge に書き込んでもエラーにならないので、続けると TLE になる。
        if (!(cin >> r)) return 0;
        if (r == "=") {
            cout << "! " << y << endl;
            return 0;
        }
    }
}
