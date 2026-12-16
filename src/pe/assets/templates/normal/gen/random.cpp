// 第 1 引数はケース番号（pe が渡す）。testlib は引数全体から乱数の種を作る。
#include "testlib.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerGen(argc, argv, 1);
    long long n_min = opt<long long>("n-min", N_MIN);
    long long n_max = opt<long long>("n-max", N_MAX);
    int n = rnd.next(n_min, n_max);
    println(n);
    vector<long long> a(n);
    for (auto& x : a) x = rnd.next(A_MIN, A_MAX);
    println(a);
}
