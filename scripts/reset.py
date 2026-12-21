"""Explicitly delete only the reserved demo resources (not other OM2M data)."""
import argparse
from src.om2m_client import OM2MClient


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--yes', action='store_true', help='confirm deleting grp_off2fCls and ae_01/02/03')
    if not p.parse_args().yes:
        p.error('This removes all content below the demo names; pass --yes to confirm')
    c = OM2MClient()
    for name in ('grp_off2fCls', 'ae_01', 'ae_02', 'ae_03'):
        c.remove_if_present(name)
        print('Removed or absent:', name)


if __name__ == '__main__':
    main()
