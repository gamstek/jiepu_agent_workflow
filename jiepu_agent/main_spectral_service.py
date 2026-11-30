"""Run the independent, single-worker mass-spectrometry service."""
import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8018)
    args = parser.parse_args()
    from macfin.spectral_service.settings import Settings
    from macfin.spectral_service.app import create_app
    import uvicorn
    settings = Settings.from_env()
    if args.host not in ('127.0.0.1','localhost','::1') and not settings.api_token:
        parser.error('监听非本机地址时必须设置SPECTRAL_API_TOKEN')
    uvicorn.run(create_app(settings),host=args.host,port=args.port,workers=1,log_level='info')


if __name__ == '__main__':
    main()
