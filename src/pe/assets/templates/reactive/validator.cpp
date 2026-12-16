#include "testlib.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerValidation(argc, argv);
    long long n = inf.readLong(N_MIN, N_MAX, "N");
    inf.readSpace();
    inf.readLong(1, n, "x");
    inf.readEoln();
    inf.readEof();
}
