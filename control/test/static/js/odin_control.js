const DEF_API_VERSION = null;

class AdapterEndpoint 
{
    constructor(adapter, api_version=DEF_API_VERSION) 
    {
        this.adapter = adapter;
        this.api_version = api_version;
        this.api_prefix = api_version ? `api/${api_version}` : 'api';
    }

    build_url(path)
    {
        return `${this.api_prefix}/${this.adapter}/${path}`;
    }

    async get_adapters()
    {
        const url = `${this.api_prefix}/adapters`;
        const result = await this.get_url(url);
            return result;
    }

    async get(path='')
    {
        const url = this.build_url(path);
        const result = await this.get_url(url);
        return result;
    }

    async get_url(url='') 
    {
        const response = await fetch(
            url,
            { 
                method: 'GET',
                headers: {'Accept': 'application/json'}
            }
        );

        if (!response.ok) {
            var message;
            try {
                const err_result = await response.json();
                message = err_result.error;
            }
            catch
            {
                message = `GET request to ${url} failed with status ${response.status}`;  
            }
            throw new Error(message);
        }
        const result = await response.json();
        return result;
    }

    async put(data, path='')
    {
        const url = this.build_url(path);
        const response = await fetch(
            url,
            {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                },
                body: JSON.stringify(data)
            }
        );

        if (!response.ok) {
            var message;
            try {
                const err_result = await response.json();
                message = err_result.error;
            }
            catch
            {
                message = `PUT request to ${url} failed with status ${response.status}`;
            }
            throw new Error(message);
        }
        const result = await response.json();
        return result;
    }

}