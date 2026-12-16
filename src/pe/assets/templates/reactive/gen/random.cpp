#include "testlib.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerGen(argc, argv, 1);
    long long n = rnd.next(N_MIN, N_MAX);
    long long x = rnd.next(1LL, n);
    println(n, x);
}
